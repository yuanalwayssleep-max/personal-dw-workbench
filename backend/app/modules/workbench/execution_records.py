"""工作台执行轮次与日志。数据库保留完整事件，任务详情只展示首尾。"""
from app.workflow.node import nodes

HEAD = 100
TAIL = 900


def attempts(task):
    for _, _, node in nodes(task):
        for attempt in node.get('attempts', []):
            yield node['code'], attempt


def remember_event(attempt, item):
    events = attempt['events']
    events.append(item)
    if len(events) > HEAD + TAIL:
        del events[HEAD:-TAIL]
        attempt['events_truncated'] = True


def append_event(db, task_id, code, number, event):
    db.execute("""INSERT INTO t_dev_task_node_log(task_id,node_code,attempt_no,event_time,kind,content)
                  VALUES (%s,%s,%s,%s,%s,%s)""",
               (task_id, code, number, event['time'], event['kind'], event['text']))


def restore_events(db, task):
    targets = {}
    for code, attempt in attempts(task):
        attempt['events'] = []
        targets[code, attempt['number']] = attempt
    if not targets:
        return
    # 持久层保留全部事件，详情接口仍按原有规则展示首尾。
    rows = db.execute('''WITH numbered AS (
            SELECT id, node_code, attempt_no,
                   row_number() OVER w AS seq, count(*) OVER w AS total
            FROM t_dev_task_node_log WHERE task_id=%s
            WINDOW w AS (PARTITION BY node_code,attempt_no ORDER BY id
                         ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
        )
        SELECT e.node_code,e.attempt_no,e.event_time,e.kind,e.content,n.total,e.id
        FROM numbered n JOIN t_dev_task_node_log e ON e.id=n.id
        WHERE n.seq<=%s OR n.seq>n.total-%s ORDER BY e.id''', (task['id'], HEAD, TAIL))
    for code, number, stamp, kind, content, total, event_id in rows:
        attempt = targets.get((code, number))
        if attempt is None:
            continue
        attempt['last_event_id'] = event_id
        events = attempt['events']
        if total > HEAD + TAIL:
            attempt['events_truncated'] = True
        events.append(dict(time=stamp, kind=kind, text=content))


def read_status(db, owner, task_id):
    row = db.execute("""
        WITH current_task AS (
            SELECT id, status, revision, body->>'current_stage' AS stage,
                   body->>'current_analysis_step' AS step
            FROM t_dev_task WHERE id=%s AND owner=%s
        )
        SELECT current_task.status, revision, stage, step, a.node_code, a.attempt_no,
               (SELECT max(id) FROM t_dev_task_node_log
                WHERE task_id=a.task_id AND node_code=a.node_code AND attempt_no=a.attempt_no)
        FROM current_task
        -- 独立重跑保持主流程位置。三步开发使用另一张运行表，不能取历史轮次充当运行中节点。
        LEFT JOIN t_dev_task_node_run a ON a.task_id=current_task.id AND
            CASE WHEN current_task.status='running' THEN a.status='running'
                 ELSE a.node_code=CASE WHEN stage='analysis' THEN step ELSE stage END END
        ORDER BY a.attempt_no DESC, a.node_code LIMIT 1
    """, (task_id, owner)).fetchone()
    if not row:
        return None
    state, revision, stage, step, node, number, cursor = row
    return dict(status=state, revision=revision, current_stage=stage, current_analysis_step=step,
                node=node, attempt=number, lastEventId=cursor or 0)


def has_attempt(db, owner, task_id, node, attempt):
    return db.execute("""
        SELECT 1 FROM t_dev_task t JOIN t_dev_task_node_run a ON t.id=a.task_id
        WHERE t.id=%s AND t.owner=%s AND a.node_code=%s AND a.attempt_no=%s
    """, (task_id, owner, node, attempt)).fetchone() is not None


def read_events(db, owner, task_id, node, attempt, after_id, limit):
    # 在一次查询中核对归属并分页。合法轮次即使游标后没有事件，也保留一行。
    rows = db.execute("""
        SELECT e.id,e.event_time,e.kind,e.content
        FROM t_dev_task t JOIN t_dev_task_node_run a ON t.id=a.task_id
        LEFT JOIN LATERAL (
            SELECT id,event_time,kind,content FROM t_dev_task_node_log
            WHERE task_id=a.task_id AND node_code=a.node_code AND attempt_no=a.attempt_no AND id>%s
            ORDER BY id LIMIT %s
        ) e ON true
        WHERE t.id=%s AND t.owner=%s AND a.node_code=%s AND a.attempt_no=%s
        ORDER BY e.id
    """, (after_id, limit + 1, task_id, owner, node, attempt)).fetchall()
    if not rows:
        return None
    items = [dict(id=i, time=stamp, kind=kind, text=text)
             for i, stamp, kind, text in rows[:limit] if i is not None]
    return dict(items=items, hasMore=len(rows) > limit, nextAfterId=items[-1]['id'] if items else after_id)
