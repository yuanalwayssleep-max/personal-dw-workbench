"""开发工作台的三段手动执行流程。任务表和父阶段共用一次 PostgreSQL 提交。"""
import asyncio
import codecs
import json
import psycopg
from uuid import uuid4

from fastapi import HTTPException

from app.agent_engine.telemetry import source
from app.core.logging import log_execution
from app.modules.workbench.store import actor_transaction
from app.infrastructure.docker.client import SandboxError
from app.modules.workbench.executor import DevelopmentExecutor
from app.modules.workbench.workspace import error, now

from app.workflow.definition import TYPES
from app.workflow.development import BUSY, blank_flows, blocked, empty_steps, fail_steps, get_flows

DIFF_LIMIT = 1024 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False) if value is not None else None


def recover(db, task):
    """启动时修复中断任务，不重放任何命令。"""
    parent = task['stages'][1]
    for item in parent.get('dev_flows', []):
        if item['status'] != 'RUNNING':
            continue
        stamp = now()
        row = db.execute('SELECT steps_json FROM t_dev_flow_run WHERE id=%s', (item['taskId'],)).fetchone()
        if row:
            steps = json.loads(row[0])
            step = fail_steps(steps, 'FAILED', stamp)
            db.execute("""UPDATE t_dev_flow_run SET status='FAILED', fail_step=%s, fail_reason=%s,
                steps_json=%s,end_time=%s,update_time=%s WHERE id=%s""",
                       (step, '后端执行中断，请重新触发', encode(steps), stamp, stamp, item['taskId']))
        item.update(status='FAILED', endTime=stamp)
        parent['status'] = task['status'] = 'failed'
        return True
    return False


class _FlowRecorder:
    """每轮独立维护日志字节游标。只在保存结果时开启事务。"""

    def __init__(self, db: psycopg.Connection, key: int):
        self.db = db
        self.key = key
        self.offset = 0

    def append_log(self, text: str) -> None:
        data = text.encode()
        self.db.execute('INSERT INTO t_dev_flow_log(flow_id,byte_offset,content) VALUES (%s,%s,%s)',
                        (self.key, self.offset, data))
        self.offset += len(data)

    def progress(self, runner: DevelopmentExecutor, *, diff: str | None = None) -> None:
        # 差异正文与同一轮的文件摘要一并提交，后续步骤的进度不覆盖正文。
        with self.db.transaction():
            if diff is not None:
                self.db.execute('UPDATE t_dev_flow_run SET diff_content=%s WHERE id=%s', (diff.encode(), self.key))
            self.db.execute("""UPDATE t_dev_flow_run SET steps_json=%s,config_json=%s,commit_id=%s,
                diff_summary_json=%s,self_check_json=%s,update_time=%s WHERE id=%s""",
                (encode(runner.steps), encode(runner.info), runner.commit, encode(runner.files),
                 encode(runner.report), now(), self.key))


class DevFlowService:
    def __init__(self, tasks, executor_factory=DevelopmentExecutor):
        self.executor_factory = executor_factory
        self.tasks = tasks
        self.db = tasks.db
        self.active = {}

    def trigger(self, task, kind, context, *, coding_prompt: str | None):
        req_id = task['id']
        reason = blocked(task, kind, context.tech_id)
        if self.tasks.closed or req_id in self.tasks.jobs:
            reason = BUSY
        if reason:
            raise error(409, 'FLOW_BUSY' if reason == BUSY else 'UPSTREAM_REQUIRED', reason)
        if kind == 'CODING' and self.tasks.orchestrator is None:
            raise error(503, 'START_FAILED', '主 Agent 尚未就绪')
        stamp = now()
        index = TYPES.index(kind)
        parent = task['stages'][1]
        flows = get_flows(task)[:index] + blank_flows()[index:]
        if kind == 'DEV_PREPARE':
            parent['sandbox'] = dict(identity=context.sandbox.identity, workspace=uuid4().hex)
        snapshot = parent.get('sandbox', {})
        if snapshot.get('identity') != context.sandbox.identity or not snapshot.get('workspace'):
            raise error(409, 'UPSTREAM_REQUIRED', '项目沙箱配置已变化，请重新准备')
        snapshot.pop('unit_tree', None)
        path = '/tmp/dw-agent-' + snapshot['workspace'] + '/repo'
        steps = empty_steps(kind)
        try:
            with actor_transaction(self.db, task['owner']):
                # 查询仓库和提示词期间任务可能已变化。锁定后只复核版本，不重新加载文档和日志。
                current = self.db.execute("""SELECT status,revision FROM t_dev_task
                    WHERE id=%s AND owner=%s FOR UPDATE""", (req_id, task['owner'])).fetchone()
                if not current:
                    raise HTTPException(404, '开发任务不存在')
                if current[0] == 'running':
                    raise error(409, 'FLOW_BUSY', BUSY)
                if current[1] != task['revision']:
                    raise error(409, 'TASK_CHANGED', '任务已更新，请刷新后重试')
                cursor = self.db.execute("""INSERT INTO t_dev_flow_run
                    (req_id,tech_doc_id,project_id,repo_url,branch,task_type,status,workspace_path,steps_json,
                     created_by,create_time,update_time) VALUES (%s,%s,%s,%s,%s,%s,'PENDING',%s,%s,%s,%s,%s) RETURNING id""",
                    (req_id, context.tech_id, task['project_id'], task['repo_url'], task['branch'], kind,
                     path, encode(steps), task['owner'], stamp, stamp))
                key = cursor.fetchone()[0]
                self.db.execute("""UPDATE t_dev_flow_run SET status='RUNNING',start_time=%s WHERE id=%s""",
                                (stamp, key))
                flows[index].update(taskId=key, status='RUNNING', startTime=stamp)
                parent.update(dev_flows=flows, status='running', tech_doc_id=context.tech_id)
                parent.pop('completed_at', None)
                if kind != 'SELF_CHECK':
                    parent.pop('changed_files', None)
                for later in task['stages'][2:]:
                    later['status'] = 'pending'
                task.update(current_stage='development', status='running')
                # 构造器只准备执行上下文。初始化失败时连同本轮记录一起回滚。
                try:
                    recorder = _FlowRecorder(self.db, key)
                    runner = self.executor_factory(
                        self.tasks.config, task, context, key, kind, steps,
                        progress=recorder.progress, append_log=recorder.append_log,
                        orchestrator=self.tasks.orchestrator, coding_prompt=coding_prompt)
                except Exception:
                    raise error(503, 'START_FAILED', '后台任务启动失败') from None
                self.tasks._write(task)
        except psycopg.IntegrityError:
            raise error(409, 'FLOW_BUSY', BUSY) from None
        self.active[req_id] = runner
        worker = self.execute(runner)
        try:
            self.tasks.jobs[req_id] = asyncio.create_task(worker)
        except Exception:
            worker.close()
            self.finish(runner, 'FAILED', '后台任务启动失败')
            raise error(503, 'START_FAILED', '后台任务启动失败') from None
        return dict(taskId=key, status='RUNNING')

    def finish(self, runner, state, reason=None):
        task = runner.task
        parent = task['stages'][1]
        stamp = now()
        item = parent['dev_flows'][TYPES.index(runner.kind)]
        item.update(status=state, endTime=stamp)
        failed = None
        if state != 'SUCCESS':
            failed = fail_steps(runner.steps, state, stamp)
            parent['status'] = task['status'] = 'failed'
        elif runner.kind == 'SELF_CHECK':
            parent.update(status='completed', completed_at=stamp)
            task.update(status='pending', current_stage='testing')
        else:
            parent['status'] = task['status'] = 'pending'
        with self.db.transaction():
            self.db.execute("""UPDATE t_dev_flow_run SET status=%s,steps_json=%s,fail_step=%s,fail_reason=%s,
                end_time=%s,update_time=%s WHERE id=%s""",
                (state, encode(runner.steps), failed, reason, stamp, stamp, runner.key))
            self.tasks._write(task)
        log_execution('development', task['id'], runner.key, runner.kind, state)
        self.active.pop(task['id'], None)
        self.tasks.jobs.pop(task['id'], None)

    async def execute(self, runner):
        log_execution('development', runner.task['id'], runner.key, runner.kind, 'RUNNING')
        state, reason = 'FAILED', None
        limit = getattr(self.tasks.config, 'development_timeout_seconds', 1800)
        try:
            async with asyncio.timeout(limit):
                with source("workbench", runner.key, project_id=runner.task.get("project_id")):
                    await runner.run()
            state = 'SUCCESS'
        except TimeoutError:
            state = 'TIMEOUT'
            reason = '执行超过30分钟' if limit == 1800 else f'执行超过{limit}秒'
        except asyncio.CancelledError:
            reason = '执行已取消'
        except SandboxError as exc:
            reason = runner.clean(str(exc))[-3000:] or '子流程执行失败'
        except OSError as exc:
            reason = '工作区读写失败：' + (exc.strerror or '请检查目录权限')
        except psycopg.Error:
            reason = '保存开发任务进度失败'
        except Exception:
            reason = '执行器异常，请检查项目沙箱与模型配置'
        finally:
            self.finish(runner, state, reason)

    def latest(self, owner, task_id, kind):
        with self.tasks.reader() as db:
            row = db.execute("""SELECT n.attributes->'dev_flows' FROM t_dev_task t
                JOIN t_dev_task_node n ON n.task_id=t.id AND n.node_code='development'
                WHERE t.id=%s AND t.owner=%s""", (task_id, owner)).fetchone()
            if not row:
                raise HTTPException(404, '开发任务不存在')
            return self.read_result(db, task_id, row[0] or blank_flows(), kind)

    @staticmethod
    def read_result(db, task_id, flows, kind):
        item = flows[TYPES.index(kind)]
        result = item | dict(steps=empty_steps(kind), failStep=None, failReason=None, configInfo=None,
                             diffSummary=None, selfCheck=None, noChanges=False)
        if not item['taskId']:
            return result
        row = db.execute("""SELECT steps_json,fail_step,fail_reason,config_json,diff_summary_json,self_check_json,
            commit_id FROM t_dev_flow_run WHERE id=%s AND req_id=%s""", (item['taskId'], task_id)).fetchone()
        if not row:
            raise error(404, 'NOT_FOUND', '子流程任务不存在')
        steps, fail_step, reason, config, files, report, commit = row
        return result | dict(steps=json.loads(steps), failStep=fail_step, failReason=reason, commitId=commit,
                             configInfo=json.loads(config) if config else None,
                             diffSummary=json.loads(files) if files else None, noChanges=files == '[]',
                             selfCheck=json.loads(report) if report else None)

    def artifact(self, user, key, offset=None):
        with self.tasks.reader() as db:
            return self._artifact(db, user, key, offset)

    @staticmethod
    def _artifact(db, user, key, offset):
        row = db.execute("""SELECT f.req_id,f.status,f.task_type FROM t_dev_flow_run f
            JOIN t_dev_task t ON f.req_id=t.id WHERE f.id=%s AND t.owner=%s""", (key, user)).fetchone()
        if not row:
            raise error(404, 'NOT_FOUND', '子流程任务不存在')
        req_id, status, kind = row
        log = offset is not None
        if not log and kind != 'CODING':
            raise error(400, 'NOT_CODING', '仅编码实现提供代码差异')
        limit = 65536 if log else DIFF_LIMIT
        if log:
            rows = db.execute("""SELECT byte_offset, content FROM t_dev_flow_log
                WHERE flow_id=%s AND byte_offset < %s AND byte_offset + octet_length(content) > %s
                ORDER BY byte_offset""", (key, offset + limit + 1, offset))
            raw = b''.join(data[max(0, offset-start):] for start, data in rows)
        else:
            raw = db.execute("""SELECT substring(diff_content FROM 1 FOR %s)
                FROM t_dev_flow_run WHERE id=%s""", (limit + 1, key)).fetchone()[0] or b''
        more = len(raw) > limit
        # offset 使用字节数；分片边缘的 UTF-8 字符留给下一页。
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        text = decoder.decode(raw[:limit], final=not more)
        if log:
            return dict(logText=text, nextOffset=offset + min(len(raw), limit) - len(decoder.getstate()[0]),
                        hasMore=more, eof=not more and status not in ('PENDING', 'RUNNING'))
        return dict(diffText=text, truncated=more, message='差异超过 1MB，仅展示前 1MB' if more else '')
