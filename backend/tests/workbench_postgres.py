"""每个用例隔离工作台数据，重开服务时复用同一个 schema。"""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.modules.workbench.flow_context import FlowContext
from app.modules.workbench.executor import DevelopmentExecutor
from app.modules.prompt.defaults import DEFAULT_PROMPTS
from app.workflow.definition import TYPES

from app.core.database import engine


def isolated_schema(case):
    name = 'test_workbench_' + uuid4().hex

    def cleanup():
        with engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS {name} CASCADE')

    case.addCleanup(cleanup)
    return name


async def complete_development(tasks, owner, task_id):
    """走实际三步状态流转和存储，仅替换外部执行器，避免连接服务器或调用模型。"""
    async def run(runner):
        runner.parent['sandbox'].update(commit='a'*40, baseline='original', tree='modified', unit_tree='modified')
        for step in runner.steps:
            step['status'] = 'SUCCESS'
        if runner.kind == 'SELF_CHECK':
            runner.report = {'conclusion': '联调通过', 'coverage': ['任务主流程'], 'failedItems': []}
        runner.progress(runner)

    with patch.object(DevelopmentExecutor, 'run', run):
        for kind in TYPES:
            task = tasks._get(owner, task_id)
            tech = task['stages'][0]['steps'][1]
            context = FlowContext(f"doc-technical-{len(tech['attempts'])}", SimpleNamespace(identity="server/1"))
            prompt = task.get('prompt_templates', {}).get('development', DEFAULT_PROMPTS['development'])
            tasks.dev_flow.trigger(task, kind, context, coding_prompt=prompt if kind == 'CODING' else None)
            await tasks.jobs[task_id]
    return tasks.get(owner, task_id)
