"""工作台代码执行。准备项目工作区、编码并登记通过单元测试的代码树。"""
import asyncio
from contextlib import asynccontextmanager
import json
from time import monotonic

from app.agents.orchestrator_agent import CodeRuntime, CodingTask
from app.core.credentials import cleaner
from app.infrastructure.docker.project_workspace import ProjectBox
from app.agent_engine.sandbox import SandboxError, SandboxRuntime, run_command
from app.infrastructure.git.sandbox import checkout, git, tree
from app.modules.workbench.flow_context import FlowFailure
from app.modules.workbench.workspace import now
from app.workflow.analysis import analysis_documents


def workspace(task, context):
    development = task['stages'][1]
    snapshot = development.get('sandbox') or {}
    if (snapshot.get('identity') != context.sandbox.identity or development.get('tech_doc_id') != context.tech_id
            or not snapshot.get('commit') or not snapshot.get('workspace') or not snapshot.get('container_id')):
        raise FlowFailure('项目沙箱或技术方案已变化，请重新执行沙箱准备')
    return ProjectBox(context.sandbox, snapshot['workspace'], container_id=snapshot['container_id']), snapshot


class DevelopmentExecutor:
    def __init__(self, config, task, context, key, kind, steps, *, progress, append_log,
                 orchestrator, coding_prompt: str | None):
        if kind == 'CODING' and not coding_prompt:
            raise ValueError('缺少代码开发提示词')
        self.coding_prompt = coding_prompt or ''
        self.orchestrator = orchestrator
        self.config, self.task, self.context = config, task, context
        self.key, self.kind, self.steps = key, kind, steps
        self.progress, self.append_log = progress, append_log
        self.parent = task['stages'][1]
        self.info = self.files = self.report = self.commit = None
        self.clean = cleaner(context.token, *(getattr(config, field, None) for field in
                                           ('deepseek_api_key', 'github_access_token')))

    def log(self, text):
        self.append_log(self.clean(text).rstrip()[:32000] + '\n')

    async def record(self, action, path, code, output):
        self.log(f'{action} {path} [exit={code}]\n{output}')

    @asynccontextmanager
    async def step(self, index):
        step = self.steps[index]
        started = monotonic()
        step.update(status='RUNNING', startTime=now())
        self.progress(self)
        self.log('开始 ' + step['name'])
        try:
            yield
        finally:
            step['durationMs'] = int((monotonic() - started) * 1000)
        step.update(status='SUCCESS', endTime=now())
        self.log('完成 ' + step['name'])
        self.progress(self)

    async def prepare(self):
        target = self.context.sandbox
        snapshot = self.parent['sandbox']
        box = ProjectBox(target, snapshot['workspace'])
        try:
            async with self.step(0):
                await SandboxRuntime(box).acquire()
                snapshot['container_id'] = box.container_id
                self.info = dict(serverId=target.server.id, instanceId=target.instance_id, container=target.target.name,
                                 branch=self.task['branch'], workspace=box.root + '/repo')
            await self._checkout(box, snapshot)
        except (Exception, asyncio.CancelledError):
            # 仅清理本轮已成功创建、尚未交付的目录，保留原始失败原因。
            if snapshot.get('container_id'):
                try:
                    await SandboxRuntime(box).release()
                except (TimeoutError, SandboxError):
                    self.log('沙箱准备失败，临时目录未能清理，请核对本轮工作区')
            raise
        finally:
            await box.close()

    async def _checkout(self, box, snapshot):
        target = self.context.sandbox
        async with self.step(1):
            self.log(await SandboxRuntime(box).check_workspace())
        async with self.step(2):
            self.commit = await checkout(box, self.task['repo_url'], self.task['branch'], self.context.token)
            self.log('检出版本 ' + self.commit)
        async with self.step(3):
            await SandboxRuntime(box).prepare(target.commands, self.clean, self.record)
            if not target.commands.prepare and not target.commands.python_venv:
                self.log('使用沙箱预装依赖')
            baseline = await tree(box, self.commit)
            snapshot.update(commit=self.commit, tree=baseline, baseline=baseline)

    async def changes(self, box, snapshot, before):
        after = await tree(box, self.commit)
        args = ['diff', '--no-ext-diff', '--no-textconv', '--no-renames']
        raw = await git(box, *args, '--numstat', '-z', before, after)
        self.files = []
        for entry in raw.rstrip('\0').split('\0'):
            if entry:
                added, removed, path = entry.split('\t', 2)
                self.files.append(dict(path=self.clean(path), additions=int(added) if added.isdigit() else None,
                                       deletions=int(removed) if removed.isdigit() else None))
        diff = await git(box, *args, before, after)
        self.progress(self, diff=self.clean(diff))
        snapshot['tree'] = after
        self.parent['changed_files'] = self.files

    async def run(self):
        if self.kind == 'DEV_PREPARE':
            await self.prepare()
            return
        async with self.step(0):
            box, snapshot = workspace(self.task, self.context)
            self.commit = snapshot['commit']
            before = await tree(box, self.commit)
            if before != snapshot['tree']:
                raise FlowFailure('工作区已发生未登记的变化，请重新准备沙箱')
        if self.kind == 'CODING':
            async with self.step(1):
                inputs = dict(requirement=self.task['requirement'], documents=analysis_documents(self.task))
                try:
                    task = CodingTask('workbench', self.coding_prompt + '\n' + json.dumps(inputs, ensure_ascii=False),
                                      f"code:workbench:{self.task['id']}:{self.key}")
                    runtime = CodeRuntime(box, self.config, self.clean, self.record,
                                          unit=tuple(self.context.sandbox.commands.unit),
                                          snapshot=lambda: tree(box, self.commit))
                    summary, _ = await self.orchestrator.run(task, runtime=runtime)
                    self.log(summary)
                except Exception:
                    await self.changes(box, snapshot, before)
                    raise
            async with self.step(2):
                await self.changes(box, snapshot, before)
                if snapshot['tree'] == snapshot['baseline']:
                    raise FlowFailure('未检测到实际代码改动')
        else:
            async with self.step(1):
                self.report = dict(conclusion='单元测试未完成', coverage=[], failedItems=['单元测试'])
                self.progress(self)
                result = await run_command(box, '单元测试', self.context.sandbox.commands.unit, self.clean, self.record)
                if await tree(box, self.commit) != before:
                    raise FlowFailure('单元测试改变了代码，请重新检查')
                self.report = dict(conclusion=result, coverage=['单元测试'], failedItems=[])
                snapshot['unit_tree'] = before
