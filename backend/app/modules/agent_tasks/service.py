"""单实例异步任务管理。停止执行、收集结果并完成清理后才发布终态。"""
import asyncio
from dataclasses import dataclass
from uuid import uuid4
from weakref import WeakValueDictionary

from fastapi import HTTPException
from sqlalchemy import select

from app.agent_engine.telemetry import source as usage_source
from app.agents.orchestrator_agent import Orchestrator
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import log_execution, task_reference
from app.agent_engine.sandbox import SandboxError, SandboxRuntime
from app.infrastructure.docker.containers import CONTAINER_ID
from app.modules.auth.access import resolve
from app.modules.auth.models import AuthUser
from app.modules.code_repository.models import CodeRepo
from app.modules.code_repository.service import CodeRepoService
from app.modules.project.scope import project_scope
from app.infrastructure.docker.project_workspace import ProjectBox
from app.modules.agent_tasks.runner import Runner, clip, failure
from app.modules.agent_tasks.schemas import TaskRequest, parse_command
from app.modules.agent_tasks.store import CLEANUP_WARNING, TaskStore
from app.modules.sandbox.project_workspace import project_sandbox

RECOVERY_BATCH_SIZE = 4


def _binding(user_id, project_id, *, payload=None):
    """仅从登录用户的项目和服务端白名单解析执行目标。"""
    with SessionLocal() as db:
        user = db.get(AuthUser, int(user_id)) if user_id.isdecimal() else None
        if not user or user.status != 'active':
            raise HTTPException(403, '账号不可用')
        access = resolve(db, user)
        if not access.allows('agent.code'):
            raise HTTPException(403, '没有代码任务执行权限')
        db.info.update(actor_id=user_id, access=access)
        if not project_id and payload:
            repo_id = db.scalar(select(CodeRepo.id).where(CodeRepo.repo_url == payload.repo_url))
            owned = set(db.scalars(project_scope(db)))
            matches = [key for key, config in settings.code_agent_projects.items()
                       if key in owned and repo_id and config.repo_id == repo_id]
            if len(matches) > 1:
                raise HTTPException(409, '仓库关联多个项目，请指定 project_id')
            project_id = matches[0] if matches else None
        if not project_id:
            raise HTTPException(409, '没有匹配的项目沙箱，请检查仓库和项目绑定')
        binding = project_sandbox(db, project_id)
        if payload is None:
            return binding, None, ''
        repo = db.get(CodeRepo, binding.commands.repo_id)
        if (not repo or repo.repo_url != payload.repo_url or not repo.default_branch
                or payload.branch and payload.branch != repo.default_branch):
            raise HTTPException(409, '仅允许使用项目绑定的仓库及登记分支')
        request = payload.model_copy(update={'project_id': project_id, 'branch': repo.default_branch})
        return binding, request, CodeRepoService(settings).credential(repo)


@dataclass
class _Run:
    run_id: int
    worker: asyncio.Task | None = None
    executing: bool = False
    reason: str = ""

    def stop(self, reason: str):
        if not self.reason:
            self.reason = reason
            # 尚未启动的协程被直接 cancel 时不会执行 finally，清理阶段也不能二次中断。
            if self.executing:
                self.worker.cancel()


class AgentTaskService:
    def __init__(self, uri: str):
        self.uri = uri
        self._runs: dict[str, _Run] = {}
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._closing = False

    async def start(self, *, orchestrator: Orchestrator | None = None):
        # 独立脚本只装配代码能力。Web 入口复用应用启动时创建的主 Agent。
        self.orchestrator = orchestrator if orchestrator is not None else Orchestrator()
        self.store = TaskStore(self.uri)
        try:
            pending = self.store.recover()
            for start in range(0, len(pending), RECOVERY_BATCH_SIZE):
                async with asyncio.TaskGroup() as batch:
                    for row in pending[start:start + RECOVERY_BATCH_SIZE]:
                        batch.create_task(self._recover(row))
        except BaseException:
            self.store.close()
            raise

    async def _box(self, workspace_id, user_id, *, row=None, payload=None):
        project_id = payload.project_id if payload else None
        container_id = None
        if row:
            previous = row['sandbox_config']
            if (not row['project_id'] or not row['repo_id'] or not previous.get('binding')
                    or not CONTAINER_ID.fullmatch(previous.get('container_id') or '')):
                raise SandboxError('历史任务缺少项目容器绑定，请重新创建任务')
            if project_id and project_id != row['project_id']:
                raise SandboxError('续跑不允许更换项目')
            project_id = row['project_id']
            container_id = previous['container_id']
        binding, request, token = await asyncio.to_thread(_binding, user_id, project_id, payload=payload)
        if row and (previous['binding'] != binding.identity or row['repo_id'] != binding.commands.repo_id):
            raise SandboxError('项目沙箱或仓库绑定已改变，请重新创建任务')
        timeout = payload.sandbox.command_timeout_seconds if payload else 600
        box = ProjectBox(binding, workspace_id, timeout, container_id=container_id)
        if not row:
            await box.pin_container()
        return box, request, token

    async def _recover(self, row):
        try:
            box, _, _ = await self._box(row["workspace_id"], row["user_id"], row=row)
            try:
                await SandboxRuntime(box).release()
            finally:
                await box.close()
        except Exception:
            self.store.finish_cleanup(row, released=False)
        else:
            self.store.finish_cleanup(row, released=True)

    async def close(self):
        self._closing = True
        active = list(self._runs.values())
        for run in active:
            run.stop("failed")
        try:
            results = await asyncio.gather(*(run.worker for run in active), return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result
        finally:
            self.store.close()

    def _owned(self, user_id: str, task_id: str, expected_run_id: int | None = None):
        row = self.store.lookup(task_id)
        if row is None or row["user_id"] != user_id:
            raise HTTPException(404, "任务不存在或无权查看")
        if expected_run_id is not None and row["run_id"] != expected_run_id:
            raise HTTPException(409, "任务轮次已变化，请刷新后重试")
        return row

    async def _check_resume(self, row, payload, box):
        config = row["sandbox_config"]
        if row["status"] == "running":
            raise HTTPException(409, "任务正在执行")
        if not row["reusable"]:
            raise HTTPException(409, "工作区已释放，可复制需求新建任务")
        image = box.binding.target.image_id
        if (row["repo_url"], row["branch"], config["image"]) != (payload.repo_url, payload.branch, image):
            raise HTTPException(409, "续跑需沿用原仓库、分支和镜像")
        try:
            if not await box.exists():
                raise HTTPException(409, "工作区已释放，可复制需求新建任务")
        except (SandboxError, TimeoutError) as exc:
            raise HTTPException(503, "无法检查沙箱状态") from exc

    async def command(self, user_id: str, question: str) -> dict:
        """按登录身份处理显式任务指令，只向会话返回结果摘要。"""
        command = parse_command(question)
        try:
            if isinstance(command, TaskRequest):
                result = await self.create(user_id, command, source="chat")
            else:
                action, task_id = command
                if action == "cancel":
                    result = await self.cancel(user_id, task_id)
                else:
                    task = await self.get(user_id, task_id)
                    # 完整 diff 和步骤留在任务库，避免向问答历史复制代码和命令输出。
                    result = {k: task[k] for k in ("task_id", "status", "summary", "test_result", "deploy_result")}
                    result["changed_files"] = [item["file_path"] for item in task["changed_files"]]
                    result["step_count"] = len(task["steps"])
        except HTTPException as exc:
            result = {"error": exc.detail, "status_code": exc.status_code}
        return result

    async def create(self, user_id: str, payload: TaskRequest, *, source="chat") -> dict:
        if self._closing:
            raise HTTPException(503, "代码任务服务正在关闭")
        task_id = payload.task_id or str(uuid4())
        # 同一任务的续跑校验与释放互斥，不跨 Docker 请求持有数据库写事务。
        async with self._locks.setdefault(task_id, asyncio.Lock()):
            row = self.store.lookup(task_id)
            if row:
                row = self._owned(user_id, task_id)
                if row["source"] != "chat":
                    raise HTTPException(409, "历史页面任务不支持通过问答续跑")
            workspace_id = row["workspace_id"] if row else uuid4().hex
            run_id = row["run_id"] + 1 if row else 1
            try:
                box, payload, token = await self._box(workspace_id, user_id, row=row, payload=payload)
            except (SandboxError, TimeoutError) as exc:
                raise HTTPException(409, str(exc)) from None
            try:
                if row:
                    await self._check_resume(row, payload, box)
                if self._closing:
                    raise HTTPException(503, "代码任务服务正在关闭")
                config = payload.sandbox.model_dump()
                config.update(binding=box.binding.identity, workdir=box.root + '/repo',
                              container_id=box.container_id, repo_id=box.binding.commands.repo_id,
                              image=box.binding.target.image_id)
                config["llm"] = {"model": settings.deepseek_model}
                text = payload.requirement.replace(token, "***") if token else payload.requirement
                for key in (settings.deepseek_api_key, settings.github_access_token):
                    if key:
                        text = text.replace(key.get_secret_value(), "***")
                payload = payload.model_copy(update={"requirement": text})
                self.store.begin(task_id, user_id, workspace_id, payload, config, run_id, source)
            except (Exception, asyncio.CancelledError):
                await box.close()
                raise
            run = self._runs[task_id] = _Run(run_id)
            worker = self._execute(
                task_id, run, box, payload, bool(row), repo_token=token, base_commit=row["base_commit"] if row else None,
            )
            try:
                run.worker = asyncio.create_task(worker)
            except Exception:
                worker.close()
                self._runs.pop(task_id)
                # 本轮尚未接触容器。保留上轮可复用的工作区及其快照，不能按执行中断销毁。
                try:
                    self._settle(task_id, run_id, failure("后台任务启动失败"), bool(row), False)
                finally:
                    try:
                        await box.close()
                    except Exception:
                        log_execution('agent', task_id, run_id, 'close', 'failed')
                raise HTTPException(503, "后台任务启动失败，请重试") from None
        return {"task_id": task_id, "status": "running"}

    async def get(self, user_id: str, task_id: str, run_id: int | None = None) -> dict:
        row = self._owned(user_id, task_id)
        result = self.store.detail(task_id, user_id, run_id)
        if not result:
            raise HTTPException(404, "任务轮次不存在或无权查看")
        status = "in_use" if row["status"] == "running" else "released"
        if row["reusable"] or row["cleanup_pending"]:
            box = None
            try:
                box, _, _ = await self._box(row["workspace_id"], row["user_id"], row=row)
                status = "retained" if await box.exists() else "released"
            except (SandboxError, TimeoutError, HTTPException):
                status = "unknown"
            finally:
                if box:
                    await box.close()
        result["workspace_status"] = status
        # 清理失败时容器可能仍在运行，但不能将未就绪的仓库用于下一轮。
        result["can_resume"] = status == "retained" and bool(row["reusable"])
        return result

    async def cancel(self, user_id: str, task_id: str, expected_run_id: int | None = None) -> dict:
        self._owned(user_id, task_id, expected_run_id)
        run = self._runs.get(task_id)
        if not run or run.reason:
            raise HTTPException(409, "任务已结束或正在停止")
        run.stop("cancelled")
        await asyncio.shield(run.worker)
        return {"task_id": task_id, "status": "cancelled"}

    async def _execute(self, task_id: str, run: _Run, box: ProjectBox, payload: TaskRequest, resume: bool,
                       *, repo_token, base_commit):
        context = ('agent', task_id, run.run_id, 'code')
        log_execution(*context, 'running')

        async def emit(kind, value):
            if run.executing and not run.reason:
                self.store.event(task_id, run.run_id, kind, value)

        runner = None
        result = failure("执行失败")
        files = None
        stage = "工作区创建"
        has_workspace = resume or not run.reason
        run.executing = True
        try:
            async with asyncio.timeout(payload.timeout_seconds):
                if not run.reason:
                    if not resume:
                        await SandboxRuntime(box).acquire()
                    stage = "自研代码 Agent 执行"
                    runner = Runner(box, payload, emit, repo_token=repo_token, base_commit=base_commit)
                    with usage_source("agent_task", task_reference(task_id)):
                        result = await runner.run(resume, orchestrator=self.orchestrator,
                                                  thread_id=f"code:task:{task_id}:{run.run_id}")
                    if runner.ready:
                        stage = "文件变更汇总"
                        files = await runner.changes()
                        if not files and result["status"] == "success":
                            result = failure("未检测到实际代码改动")
        except asyncio.CancelledError:
            run.reason = run.reason or "failed"
        except TimeoutError:
            run.reason = run.reason or "timeout"
        except Exception as exc:
            result = failure(f"{stage}失败" + (f"，{exc}" if isinstance(exc, SandboxError) else ""))
        finally:
            run.executing = False

        ready = runner.ready if runner else resume
        reusable = ready and payload.sandbox.keep_alive
        cleanup_pending = False
        warning = ""
        if (run.reason and has_workspace) or (result["status"] == "failed" and reusable):
            try:
                await box.interrupt()
                if runner and runner.ready and files is None:
                    async with asyncio.timeout(15):
                        files = await runner.changes()
            except Exception:
                reusable = False
                warning = " 停止进程或提取部分改动失败。"
        if runner:
            # 先提交快照、基准和原始补丁，容器回收期间若服务重启仍能下载。
            try:
                self.store.save_snapshot(task_id, run.run_id, files, patch=runner.patch if files is not None else None,
                                         patch_error=runner.patch_error, base_commit=runner.base_commit,
                                         actual_branch=runner.actual_branch)
            except Exception:
                warning += " 任务结果保存失败，已保留上轮快照。"
        if has_workspace and (not reusable or run.reason == "failed"):
            reusable = False
            try:
                await SandboxRuntime(box).release()
            except Exception:
                cleanup_pending = True
                warning += CLEANUP_WARNING
        try:
            await box.close()
        except Exception:
            warning += " 远程通道关闭失败。"
        if run.reason:
            reason = {"cancelled": "任务已取消", "timeout": "任务超时", "failed": "服务重启，任务中断"}
            message = runner.last_message if runner else ""
            result["status"] = run.reason
            result["summary"] = reason[run.reason] + ("。" + message if message else "")
        elif warning:
            result["status"] = "failed"
        result["summary"] = clip(result["summary"] + warning)
        try:
            self._settle(task_id, run.run_id, result, reusable, cleanup_pending)
        finally:
            self._runs.pop(task_id)

    def _settle(self, task_id, run_id, result, reusable, cleanup_pending):
        try:
            updated = self.store.finish(task_id, run_id, result, reusable, cleanup_pending)
        except Exception:
            result = failure("任务结果保存失败")
            updated = self.store.finish(task_id, run_id, result, reusable, cleanup_pending)
        if updated:
            log_execution('agent', task_id, run_id, 'code', result['status'])
