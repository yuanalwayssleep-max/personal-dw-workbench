"""开发工作台。负责用户任务、执行受理、生命周期和事务边界。"""
import asyncio
import fcntl
from copy import deepcopy
import psycopg
from uuid import uuid4

from fastapi import HTTPException

from app.core.logging import log_execution
from app.core.config import settings
from app.workflow import transition
from app.workflow.analysis import analysis_steps, public_step
from app.workflow.definition import STAGES, TYPES
from app.workflow.development import blank_flows
from app.workflow.node import flow
from app.modules.prompt.defaults import DEFAULT_PROMPTS
from app.modules.workbench.execution_plan import prepare_attempt, select_retry, select_run
from app.modules.workbench.node_execution import execute_node
from app.modules.workbench.prompts import update_templates
from app.modules.workbench.execution_stream import ExecutionSignals
from app.modules.workbench.store import WORKBENCH_SCHEMA, actor_transaction, execution_reader, open_read_pool, open_store
from app.modules.workbench.task_records import (
    TASK_COLUMNS, list_headers, read_document, read_flow_state, read_flow_tree, read_task, write_task,
)
from app.modules.workbench import execution_records
from app.modules.workbench.development_flow import DevFlowService, recover
from app.modules.workbench.workspace import (
    BUSY, TRIGGER_FAILED, RequirementWorkspace, error, now,
)


class DevelopmentWorkbench:
    def __init__(self, config=None, *, orchestrator=None):
        self.orchestrator = orchestrator
        self.config = config or settings
        self.root = self.config.development_root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = (self.root / '.worker.lock').open('a')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            raise HTTPException(503, '开发工作台需由单个后端实例运行') from None
        try:
            self.schema = getattr(self.config, 'workbench_schema', WORKBENCH_SCHEMA)
            self.db = open_store(self.schema)
            self._initialize()
            self.read_pool = open_read_pool()
        except BaseException:
            if hasattr(self, 'db'):
                self.db.close()
            self.lock.close()
            raise

    def _initialize(self):
        self.workspace = RequirementWorkspace(self.db)
        self.jobs = {}
        self.execution_signals = ExecutionSignals()
        self.dev_flow = DevFlowService(self)
        self.closed = False
        # 进程重启不会冒充继续运行，也不会自动重放部署命令。
        rows = self.db.execute(f"""SELECT {TASK_COLUMNS} FROM t_dev_task t
            WHERE status='running' OR EXISTS (SELECT FROM t_dev_task_node n WHERE n.task_id=t.id
                AND n.attributes->'dev_flows' @> '[{{"status":"RUNNING"}}]')""")
        for row in rows:
            with self.db.transaction():
                task = read_task(self.db, row)
                running = task['status'] == 'running'
                if running:
                    transition.interrupt(task, 'failed', '后端执行中断，请检查记录后重试', now())
                if recover(self.db, task) or running:
                    self._write(task)

    def _write(self, task):
        task['updated_at'] = now()
        task['revision'] += 1
        write_task(self.db, task)
        # 当前事务同步执行，订阅协程在提交后才会恢复读取。
        self.execution_signals.notify(task['id'])

    def _save(self, task, *, reset_development=False):
        with actor_transaction(self.db, task['owner']):
            if reset_development:
                transition.reset_development(task)
            self._write(task)

    def reader(self):
        return execution_reader(self.read_pool, self.schema)

    def execution_status(self, owner, task_id):
        with self.reader() as db:
            status = execution_records.read_status(db, owner, task_id)
        if status is None:
            raise HTTPException(404, '开发任务不存在')
        return status

    def check_execution_attempt(self, owner, task_id, node, attempt):
        with self.reader() as db:
            found = execution_records.has_attempt(db, owner, task_id, node, attempt)
        if not found:
            raise HTTPException(404, '任务执行轮次不存在')

    def execution_events(self, owner, task_id, node, attempt, after_id, limit):
        with self.reader() as db:
            page = execution_records.read_events(db, owner, task_id, node, attempt, after_id, limit)
        if page is None:
            raise HTTPException(404, '任务执行轮次不存在')
        return page

    def _get(self, owner, task_id, *, db=None, with_events=True):
        db = self.db if db is None else db
        row = db.execute(f'SELECT {TASK_COLUMNS} FROM t_dev_task WHERE id=%s AND owner=%s',
                         (task_id, owner)).fetchone()
        if not row:
            raise HTTPException(404, '开发任务不存在')
        task = read_task(db, row)
        if with_events:
            execution_records.restore_events(db, task)
        return task

    def snapshot(self, owner, task_id, *, with_events=False):
        with self.reader() as db:
            return self._get(owner, task_id, db=db, with_events=with_events)

    def check_owner(self, owner, task_id):
        with self.reader() as db:
            RequirementWorkspace(db).check_owner(owner, task_id)

    def messages(self, owner, task_id, page, size):
        with self.reader() as db:
            return RequirementWorkspace(db).messages(owner, task_id, page, size)

    def flow_tree(self, owner, task_id):
        with self.reader() as db:
            task = read_flow_tree(db, owner, task_id)
        if task is None:
            raise HTTPException(404, '开发任务不存在')
        task['stages'][1].setdefault('dev_flows', blank_flows())
        return flow(task)

    def flow_state(self, owner, task_id):
        with self.reader() as db:
            task = read_flow_state(db, owner, task_id)
        if task is None:
            raise HTTPException(404, '开发任务不存在')
        return task

    def public(self, task, defaults=DEFAULT_PROMPTS):
        analysis, development, *later = task['stages']
        steps = [public_step(task['name'], step) for step in analysis['steps']]
        development = development.copy()
        development.pop('sub_stages', None)
        development.setdefault('dev_flows', blank_flows())
        return {k: v for k, v in task.items() if k != 'owner'} | {
            'stages': [analysis | {'steps': steps}, development, *later],
            'prompt_templates': defaults | task.get('prompt_templates', {}),
            'default_prompts': defaults.copy(),
        }

    def get(self, owner, task_id, *, defaults=DEFAULT_PROMPTS):
        with self.reader() as db:
            return self.public(self._get(owner, task_id, db=db), defaults)

    def list(self, owner, keyword='', page=1, page_size=20):
        with self.reader() as db:
            rows, total = list_headers(db, owner, keyword, page, page_size)
        return {'items': [{k: v for k, v in row.items() if k not in ('owner', 'stages', 'prompt_templates', 'default_prompts')}
                          for row in rows], 'total': total}

    def create(self, owner, payload, repo, project_name=None, *, dev_server_name, defaults=DEFAULT_PROMPTS):
        task = dict(id=uuid4().hex, owner=owner, name=payload.name,
                    dev_server_id=payload.dev_server_id, dev_server_name=dev_server_name,
                    project_id=payload.project_id, project_name=project_name,
                    repo_id=repo.id, repo_url=repo.repo_url, branch=repo.default_branch,
                    requirement=payload.requirement, deployment_target=payload.deployment_target.strip(),
                    deployment_instructions=payload.deployment_instructions.strip(),
                    status='pending', created_at=now(), updated_at=now(), revision=0, session_id=None,
                    current_stage='analysis', stages=[dict(code=code, name=name, status='pending', attempts=[])
                                                      for code, name in STAGES])
        task['stages'][0]['steps'] = analysis_steps(task['name'])
        task['current_analysis_step'] = 'product'
        with actor_transaction(self.db, owner):
            self._write(task)
        return self.public(task, defaults)

    def update_server(self, owner, task_id, body, server_name, *, defaults=DEFAULT_PROMPTS):
        task = self._get(owner, task_id)
        if task['status'] == 'running' or task_id in self.jobs or task['revision'] != body.expected_revision:
            raise HTTPException(409, '任务正在执行或版本已更新，请刷新后重试')
        if task['dev_server_id'] != body.dev_server_id:
            task.update(dev_server_id=body.dev_server_id, dev_server_name=server_name)
            changed = bool(task['stages'][1].get('dev_flows'))
            if changed:
                for later in task['stages'][1:]:
                    later['status'] = 'pending'
                task.update(current_stage='development', status='pending')
            self._save(task, reset_development=changed)
        return self.public(task, defaults)

    def document(self, owner, task_id, step_code, number):
        with self.reader() as db:
            row = read_document(db, owner, task_id, step_code, number)
        if row is None:
            raise HTTPException(404, '开发任务不存在')
        if not (row[1] or '').strip():
            raise HTTPException(404, '该轮设计文档尚未生成')
        return row

    def deployment(self, owner, task_id, body, *, defaults=DEFAULT_PROMPTS):
        task = self._get(owner, task_id)
        if task['status'] == 'running' or task['revision'] != body.expected_revision:
            raise HTTPException(409, '任务正在执行或版本已更新，请刷新后重试')
        task.update(deployment_target=body.deployment_target, deployment_instructions=body.deployment_instructions)
        task['stages'][3]['status'] = 'pending'
        task['status'] = 'pending'
        self._save(task)
        return self.public(task, defaults)

    def prompts(self, owner, task_id, body, *, defaults=DEFAULT_PROMPTS):
        task = self._get(owner, task_id)
        if task['status'] == 'running' or task_id in self.jobs:
            raise HTTPException(409, '任务执行中不能修改提示词，请执行结束后重试')
        if task['revision'] != body.expected_revision:
            raise HTTPException(409, '任务记录已更新，请刷新后重试；当前提示词尚未覆盖')
        changed, dirty = update_templates(task, body.prompts, defaults)
        if changed:
            transition.invalidate_prompts(task, changed)
        if dirty:
            self._save(task)
        return self.public(task, defaults)

    def _development_output(self, task):
        development = task['stages'][1]
        flows = development.get('dev_flows') or []
        if (not development.get('completed_at') or tuple(item.get('taskType') for item in flows) != TYPES
                or any(item.get('status') != 'SUCCESS' or not item.get('taskId') for item in flows)):
            raise HTTPException(409, '请先完成沙箱准备、代码开发和开发联调')
        latest = self.dev_flow.read_result(self.db, task['id'], flows, 'SELF_CHECK')
        return [dict(stage='代码开发', files=development.get('changed_files', []), selfCheck=latest['selfCheck'])]

    def _launch(self, task, index, context, step_index):
        worker = self._execute(task, index, context, step_index)
        try:
            self.jobs[task['id']] = asyncio.create_task(worker)
        except Exception:
            worker.close()
            raise

    def _start(self, task, index, step_index, instruction, defaults, context, *, retry=False, confirm_release=False):
        """按读取版本受理，提交后再入队。启动失败仅补偿本轮，保留重跑发起消息。"""
        original = deepcopy(task)
        node = task['stages'][index]
        if step_index is not None:
            node = node['steps'][step_index]
        delivery = self._development_output(task) if index >= 2 else []
        attempt = prepare_attempt(task, index, step_index, instruction, defaults, delivery)
        if index == 3:
            attempt['release_confirmed'] = confirm_release
        if retry:
            node['reexecute_flag'] = attempt['standalone'] = True
        else:
            transition.begin(task, index, step_index, node)
            if index == 0:
                transition.reset_development(task)
        stamp = task['updated_at'] = attempt['started_at']
        task['revision'] += 1
        message = None
        try:
            with actor_transaction(self.db, task['owner']):
                if not write_task(self.db, task, expected_revision=original['revision'], require_idle=True):
                    if retry:
                        raise error(409, 'REEXECUTE_BUSY', BUSY)
                    raise HTTPException(409, '任务记录已更新，请刷新后重试')
                if retry:
                    message = self.workspace.record_start(task['id'], node, stamp)
        except psycopg.Error:
            if retry:
                raise error(503, 'REEXECUTE_FAILED', TRIGGER_FAILED) from None
            raise HTTPException(503, '任务保存失败，请重试') from None
        try:
            self._launch(task, index, context, step_index)
        except Exception:
            with actor_transaction(self.db, task['owner']):
                write_task(self.db, original, expected_revision=task['revision'])
            if retry:
                raise error(503, 'REEXECUTE_FAILED', TRIGGER_FAILED) from None
            raise HTTPException(503, '后台任务启动失败，请重试') from None
        self.execution_signals.notify(task['id'])
        return message

    async def reexecute(self, owner, task_id, node_id, credential, confirm_release=False, *,
                        defaults=DEFAULT_PROMPTS, instruction: str | None = None):
        task = await asyncio.to_thread(self.snapshot, owner, task_id)
        index, step_index = select_retry(task, node_id, confirm_release, busy=task_id in self.jobs)
        if self.orchestrator is None:
            raise HTTPException(503, '主 Agent 尚未就绪')
        if self.closed:
            raise error(503, 'REEXECUTE_FAILED', TRIGGER_FAILED)
        context = None if index == 0 else await credential(task)
        if self.closed or task_id in self.jobs:
            raise error(409, 'REEXECUTE_BUSY', BUSY)
        # 省略说明时沿用聊天记录，空字符串表示用户已清空。
        if instruction is None:
            instruction = self.workspace.instruction(task_id)
        message = self._start(task, index, step_index, instruction, defaults, context,
                              retry=True, confirm_release=confirm_release)
        return dict(nodeId=node_id, status='RUNNING', reexecuteTime=task['updated_at'], message=message)

    async def run(self, owner, task_id, request, context=None, *, defaults=DEFAULT_PROMPTS, credential=None):
        task = await asyncio.to_thread(self.snapshot, owner, task_id, with_events=True)
        if request.stage in ('testing', 'release') and credential is not None:
            context = await credential(task)
        index, step_index = select_run(task, request, closed=self.closed, busy=task_id in self.jobs)
        if self.orchestrator is None:
            raise HTTPException(503, '主 Agent 尚未就绪')
        if index != 0 and context is None:
            raise HTTPException(409, '项目执行环境暂不可用')
        self._start(task, index, step_index, request.instruction, defaults, context,
                    confirm_release=request.confirm_release)
        return self.public(task, defaults)

    async def cancel(self, owner, task_id, *, defaults=DEFAULT_PROMPTS):
        await self._stop_job(owner, task_id)
        return await asyncio.to_thread(self.get, owner, task_id, defaults=defaults)

    async def _stop_job(self, owner, task_id):
        task = self._get(owner, task_id, with_events=False)
        job = self.jobs.get(task_id)
        if not job:
            raise HTTPException(409, '任务当前未在执行')
        job.cancel()
        try:
            await job
        except asyncio.CancelledError:
            # 协程尚未运行时也需完成状态收尾。
            if task_id in self.dev_flow.active:
                self.dev_flow.finish(self.dev_flow.active[task_id], 'FAILED', '执行已取消')
            elif task['status'] == 'running':
                transition.interrupt(task, 'cancelled', '执行已取消', now())
                self._save(task)
        if self.jobs.get(task_id) is job:
            self.jobs.pop(task_id)

    async def close(self):
        if self.closed:
            return
        self.closed = True
        for task_id in list(self.jobs):
            if task_id not in self.jobs:
                continue
            row = self.db.execute('SELECT owner FROM t_dev_task WHERE id=%s', (task_id,)).fetchone()
            await self._stop_job(row[0], task_id)
        self.read_pool.close()
        self.db.close()
        self.lock.close()

    async def _execute(self, task, index, context, step_index=None):
        stage = task['stages'][index] if step_index is None else task['stages'][0]['steps'][step_index]
        attempt = stage['attempts'][-1]
        trace = ('workbench', task['id'], attempt['number'], stage['code'])
        log_execution(*trace, 'running')

        def record(item):
            execution_records.remember_event(attempt, item)
            with self.db.transaction():
                execution_records.append_event(self.db, task['id'], stage['code'], attempt['number'], item)
            self.execution_signals.notify(task['id'])

        try:
            await execute_node(task, stage, index, context, config=self.config, agent=self.orchestrator,
                               record=record)
            attempt['finished_at'] = now()
            new_plan = transition.finish(task, index, step_index, stage, attempt)
            self._save(task, reset_development=new_plan)
            log_execution(*trace, attempt['status'])
        finally:
            self.jobs.pop(task['id'], None)
