"""遍历任务快照，将节点和各轮状态转成工作区流程树。"""
STATUS = {'completed': 'SUCCESS', 'running': 'RUNNING', 'pending': 'NOT_STARTED',
          'failed': 'FAILED', 'blocked': 'FAILED', 'cancelled': 'FAILED'}


def nodes(task):
    for i, stage in enumerate(task['stages']):
        yield i, None, stage
        for j, step in enumerate(stage.get('steps', [])):
            yield i, j, step


def describe(node):
    # 旧版分析主节点由三个子阶段汇总，没有独立轮次。单节点重跑不改变父节点的起止时间。
    latest = node['attempts'][-1] if node['attempts'] else {}
    start, end = latest.get('started_at'), latest.get('finished_at')
    if node.get('steps') and not latest.get('standalone'):
        attempts = [a for s in node['steps'] for a in s['attempts'] if not a.get('standalone')]
        start = min((a['started_at'] for a in attempts if a.get('started_at')), default=None)
        end = max((a['finished_at'] for a in attempts if a.get('finished_at')), default=None)
    status = STATUS[node['status']]
    if status == 'NOT_STARTED':
        start = end = None
    if status == 'RUNNING':
        end = None
    return dict(nodeId=node['code'], nodeName=node['name'], status=status, startTime=start,
                endTime=end, reexecuteFlag=int(bool(node.get('reexecute_flag'))), children=[])


def flow(task):
    tree = []
    count = running = 0
    for _, child, node in nodes(task):
        item = describe(node)
        (tree if child is None else tree[-1]['children']).append(item)
        count += 1
        running += item['status'] == 'RUNNING'
        if node.get('dev_flows'):
            item['reexecutable'] = False
            item['endTime'] = node.get('completed_at', item['endTime'])
            for stage in node['dev_flows']:
                status = {'PENDING': 'NOT_STARTED', 'TIMEOUT': 'FAILED'}.get(stage['status'], stage['status'])
                item['children'].append(dict(nodeId=stage['taskType'], nodeName=stage['name'], status=status,
                                             startTime=stage['startTime'], endTime=stage['endTime'],
                                             reexecuteFlag=0, reexecutable=False, children=[]))
                count += 1
                running += status == 'RUNNING'
    return dict(nodeCount=count, runningCount=running, list=tree)
