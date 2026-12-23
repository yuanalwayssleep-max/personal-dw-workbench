"""执行单轮设计、测试或发布。节点状态推进和最终提交由工作台服务负责。"""
import asyncio
from uuid import uuid4

from app.agent_engine.telemetry import source
from app.agents.orchestrator_agent import DesignTask, DocumentRejected, ReleaseRuntime, ReleaseTask, SupervisionError
from app.core.credentials import cleaner
from app.modules.workbench.executor import workspace
from app.infrastructure.docker.client import SandboxError
from app.infrastructure.git.sandbox import tree
from app.modules.workbench.artifacts import apply_report
from app.modules.workbench.workspace import now


class DesignFailure(RuntimeError):
    """可向用户展示的设计失败信息。"""


async def _design(agent, config, task_id, stage, attempt, prompt, event):
    thread = f"workbench:{task_id}:{stage['code']}:{attempt['number']}:{uuid4().hex}"
    attempt['session_id'] = thread
    event('system', f"调用需求分析 Agent · {stage['name']}")
    try:
        async with asyncio.timeout(getattr(config, 'development_timeout_seconds', 1800)):
            report = await agent.run(DesignTask('workbench', stage['code'], prompt, thread))
    except TimeoutError:
        raise
    except SupervisionError as exc:
        raise DesignFailure(str(exc)) from None
    except DocumentRejected as exc:
        raise DesignFailure(f'文档复核未通过。{exc}') from None
    except Exception as exc:
        event('system', f'需求分析 Agent 执行失败（{type(exc).__name__}）')
        raise DesignFailure('需求分析 Agent 未返回有效文档，请检查模型服务和章节格式后重试') from None
    event('system', report['summary'])
    return report


async def verify_or_release(task, context, index, attempt, clean, event, *, agent):
    if index not in (2, 3):
        raise SandboxError('不支持的测试或发布节点')
    box, snapshot = workspace(task, context)
    tests = task['stages'][2]['attempts']
    passed = tests[-1] if index == 3 and tests and tests[-1]['status'] == 'completed' else {}
    request = ReleaseTask(
        'workbench', 'regression' if index == 2 else 'deploy',
        commit=snapshot['commit'], tree=snapshot.get('tree'), unit_tree=snapshot.get('unit_tree'),
        tested_tree=passed.get('tested_tree'), repo_id=task['repo_id'], target=task['deployment_target'],
        confirmed=attempt.get('release_confirmed', False),
    )
    evidence = [f'代码树 {request.tree}', f'项目沙箱 {context.sandbox.instance_id}']

    async def record(action, program, code, output):
        event('command', f'{action} {program} [exit={code}]\n{output}')
        evidence.append(f'{action} exit={code}')

    runtime = ReleaseRuntime(box, context.sandbox.commands, clean, record, read_tree=tree)
    result = await agent.run(request, runtime=runtime)
    if index == 2:
        attempt['tested_tree'] = result.tested_tree
    return dict(status='completed', summary=result.summary, evidence=evidence)


async def execute_node(task, stage, index, context, *, config, agent, record):
    attempt = stage['attempts'][-1]
    clean = cleaner(*(getattr(config, field, None) for field in
                      ('deepseek_api_key', 'github_access_token')))

    def event(kind, value):
        record(dict(time=now(), kind=kind, text=clean(value).replace('\x00', '�')[:12000]))

    try:
        prompt = attempt['prompt_snapshot']['rendered']
        if index == 0:
            with source("workbench_design", task["id"], project_id=task.get("project_id")):
                report = await _design(agent, config, task['id'], stage, attempt, prompt, event)
        else:
            with source("workbench", task["id"], project_id=task.get("project_id")):
                async with asyncio.timeout(config.development_timeout_seconds):
                    report = await verify_or_release(task, context, index, attempt, clean, event, agent=agent)
        apply_report(attempt, report, clean)
    except asyncio.CancelledError:
        attempt.update(status='cancelled', summary='执行已取消，已有步骤保留；取消发布不代表已回滚')
    except TimeoutError:
        attempt.update(status='failed', summary='执行超时，已有步骤保留，请检查后重试')
    except SandboxError as exc:
        attempt.update(status='failed', summary=clean(str(exc))[:2000])
    except DesignFailure as exc:
        attempt.update(status='failed', summary=str(exc))
    except Exception:
        attempt.update(status='failed', summary='节点执行失败，请检查项目沙箱或模型返回格式')
