"""开发子流程和技术方案版本绑定的前置校验。"""
from app.workflow.analysis import latest_document
from app.workflow.definition import ANALYSIS_STEPS, NAMES, STEPS, TYPES

BUSY = '当前需求已有子流程执行中，请勿重复触发'


def empty_steps(kind):
    return [dict(name=name, status='PENDING', startTime=None, endTime=None, durationMs=0) for name in STEPS[kind]]


def blank_flows():
    return [dict(taskType=k, name=n, taskId=None, status='PENDING', startTime=None, endTime=None)
            for k, n in zip(TYPES, NAMES)]


def get_flows(task):
    return task['stages'][1].get('dev_flows') or blank_flows()


def blocked(task, kind, tech_id):
    if task['status'] == 'running':
        return BUSY
    analysis = task['stages'][0]
    if (analysis['status'] != 'completed' or len(analysis['steps']) != len(ANALYSIS_STEPS)
            or any(step['status'] != 'completed' or not latest_document(step) for step in analysis['steps'])):
        return '请先完成需求分析的三个设计阶段'
    index = TYPES.index(kind)
    if index:
        parent = task['stages'][1]
        previous = get_flows(task)[index - 1]
        if previous['status'] != 'SUCCESS' or parent.get('tech_doc_id') != tech_id:
            return '请先完成' + NAMES[index - 1]
    return None


def fail_steps(steps, state, stamp):
    step = next((s for s in steps if s['status'] != 'SUCCESS'), steps[-1])
    step.update(status=state, endTime=stamp)
    return step['name']
