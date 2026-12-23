"""首次执行、独立重跑和完成时的状态迁移。只操作内存中的任务快照。"""
from app.workflow.definition import ANALYSIS_STEPS, STAGES
from app.workflow.node import nodes


def reset_development(task):
    """仅移除当前交付引用，历史执行和差异继续保留。"""
    for field in ('completed_at', 'dev_flows', 'tech_doc_id', 'changed_files', 'sandbox'):
        task['stages'][1].pop(field, None)


def interrupt(task, status, summary, stamp):
    task['status'] = status
    for _, _, node in nodes(task):
        if node['status'] != 'running':
            continue
        node['status'] = status
        node.pop('reexecute_flag', None)
        if node['attempts'] and node['attempts'][-1]['status'] == 'running':
            node['attempts'][-1].update(status=status, finished_at=stamp, summary=summary)


def invalidate_prompts(task, changed):
    """从最早受影响的节点开始失效，保留更早的阻塞或失败状态。"""
    analysis, development, *later = task['stages']
    steps = analysis['steps']
    ordered = [*steps, development, *later]
    first = next(i for i, node in enumerate(ordered) if node['code'] in changed)
    for node in ordered[first:]:
        node['status'] = 'pending'
    if first <= len(steps):
        reset_development(task)
    pending = next((step for step in steps if step['status'] != 'completed'), None)
    analysis['status'] = pending['status'] if pending else 'completed'
    if pending:
        task['current_analysis_step'] = pending['code']
    current = next(stage for stage in task['stages'] if stage['status'] != 'completed')
    task.update(current_stage=current['code'], status=current['status'])


def begin(task, index, step_index, stage):
    for later in task['stages'][index + 1:]:
        # 保留历史记录，但上游重做后下游结果不再代表当前代码。
        later['status'] = 'pending'
    if step_index is not None:
        for later in task['stages'][0]['steps'][step_index + 1:]:
            later['status'] = 'pending'
        task['stages'][0]['status'] = 'running'
        task['current_analysis_step'] = stage['code']
    task['current_stage'] = STAGES[index][0]


def finish(task, index, step_index, stage, attempt):
    """返回是否要在保存任务的同一事务内重置开发阶段。"""
    stage['status'] = attempt['status']
    standalone = stage.pop('reexecute_flag', False)
    new_plan = (standalone and stage['code'] == 'technical' and stage['status'] == 'completed'
                and bool(task['stages'][1].get('dev_flows')))
    if new_plan:
        # 旧开发结果仍可审计，但不能以旧方案的准备记录执行新方案。
        for later in task['stages'][1:]:
            later['status'] = 'pending'
        task['current_stage'] = 'development'
    # 首次验收失败后从会话补跑成功，也要解锁开发，不改变已经进入后续阶段的任务。
    if (standalone and step_index is not None and task['current_stage'] == 'analysis'
            and all(s['status'] == 'completed' for s in task['stages'][0]['steps'])):
        task['stages'][0]['status'] = 'completed'
        task['current_stage'] = 'development'
        task.pop('current_analysis_step', None)
        task.pop('analysis_upgrade_notice', None)
    if step_index is not None and not standalone:
        task['stages'][0]['status'] = ('completed' if all(s['status'] == 'completed' for s in task['stages'][0]['steps'])
                                     else 'pending' if stage['status'] == 'completed' else stage['status'])
        if stage['status'] == 'completed' and step_index < 2:
            task['current_analysis_step'] = ANALYSIS_STEPS[step_index + 1][0]
        elif stage['status'] == 'completed':
            task['current_stage'] = 'development'
            task.pop('analysis_upgrade_notice', None)
    statuses = [node['status'] for _, _, node in nodes(task)]
    task['status'] = (stage['status'] if stage['status'] != 'completed' else
                      next((s for s in statuses if s in ('failed', 'blocked', 'cancelled')),
                           'pending' if 'pending' in statuses else 'completed'))
    if not standalone and stage['status'] == 'completed' and index < 3 and (step_index is None or step_index == 2):
        task['current_stage'] = STAGES[index + 1][0]
    return new_plan
