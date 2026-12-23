"""工作台节点准入、输入版本和执行轮次。只读取或更新传入的任务快照。"""
from fastapi import HTTPException

from app.modules.workbench.prompts import prompt_snapshot
from app.modules.workbench.workspace import BUSY, UNSUPPORTED, error, now
from app.workflow.analysis import analysis_filename, latest_document
from app.workflow.definition import ANALYSIS_STEPS, STAGES
from app.workflow.node import STATUS, nodes


def _check_release(task, confirmed):
    if not confirmed or not task['deployment_target'] or not task['deployment_instructions']:
        raise HTTPException(400, '发布前请配置目标环境、部署方式，并明确确认发布')
    development, testing = task['stages'][1:3]
    finished = development.get('completed_at')
    if (any(node['status'] != 'completed' for i, _, node in nodes(task) if i < 3)
            or not finished or not testing['attempts']
            or finished > (testing['attempts'][-1].get('started_at') or '')):
        raise HTTPException(409, '请先完成当前代码的测试验证')


def select_run(task, request, *, closed, busy):
    if request.stage == 'development':
        raise HTTPException(409, '请按顺序执行沙箱准备、代码开发和开发联调')
    if closed:
        raise HTTPException(503, '执行服务正在关闭')
    if task['status'] == 'running' or busy:
        raise HTTPException(409, '任务正在执行，请勿重复启动')
    if task['revision'] != request.expected_revision:
        raise HTTPException(409, '任务记录已更新，请刷新后重试')
    index = [code for code, _ in STAGES].index(request.stage)
    if any(n['status'] != 'completed' for i, _, n in nodes(task) if i < index):
        raise HTTPException(409, '请先完成前置节点')
    if request.stage == 'release':
        _check_release(task, request.confirm_release)
    step_index = None
    if request.stage == 'analysis':
        step_code = request.analysis_step or task.get('current_analysis_step')
        if step_code is None:
            raise HTTPException(409, '请选择要重新执行的设计阶段')
        step_index = [code for code, _, _ in ANALYSIS_STEPS].index(step_code)
        steps = task['stages'][0]['steps']
        if any(s['status'] != 'completed' or not s['attempts'] or not s['attempts'][-1].get('document_markdown', '').strip()
               for s in steps[:step_index]):
            raise HTTPException(409, '请先完成上一设计阶段并生成文档')
    elif request.analysis_step is not None:
        raise HTTPException(400, '仅需求分析节点支持设计子阶段')
    return index, step_index


def select_retry(task, node_id, confirm_release, *, busy):
    choice = next((item for item in nodes(task) if item[2]['code'] == node_id), None)
    if node_id == 'development' or not choice or STATUS[choice[2]['status']] not in ('SUCCESS', 'FAILED'):
        raise error(409, 'NODE_NOT_EXECUTABLE', UNSUPPORTED)
    if (busy or task['status'] == 'running'
            or any(n.get('reexecute_flag') or n['status'] == 'running' for _, _, n in nodes(task))):
        raise error(409, 'REEXECUTE_BUSY', BUSY)
    index, step_index, _ = choice
    if node_id == 'release':
        _check_release(task, confirm_release)
    return index, step_index


def analysis_input(task, step_index):
    if step_index == 0:
        return dict(filename='原始需求', content=task['requirement'], source_step=None, source_attempt=None)
    previous = task['stages'][0]['steps'][step_index - 1]
    attempt = latest_document(previous)
    if attempt is None:
        raise HTTPException(409, '请先完成上一设计阶段并生成文档')
    return dict(filename=attempt.get('filename', previous['filename']), content=attempt['document_markdown'],
                source_step=previous['code'], source_attempt=attempt['number'])


def prepare_attempt(task, index, step_index, instruction, defaults, delivery):
    stage = task['stages'][index] if step_index is None else task['stages'][index]['steps'][step_index]
    if len(stage['attempts']) >= 100:
        raise HTTPException(409, '该节点已达到 100 轮执行上限，请新建任务')
    attempt = dict(number=len(stage['attempts']) + 1, status='running', started_at=now(), finished_at=None,
                   instruction=instruction, summary='', evidence=[], events=[], session_id=None)
    if step_index is not None:
        attempt.update(filename=analysis_filename(task['name'], stage['code']),
                       input_document=analysis_input(task, step_index), document_markdown='', questions=[])
    attempt['prompt_snapshot'] = prompt_snapshot(task, stage, attempt, index, defaults, delivery)
    stage['attempts'].append(attempt)
    stage['status'] = task['status'] = 'running'
    return attempt
