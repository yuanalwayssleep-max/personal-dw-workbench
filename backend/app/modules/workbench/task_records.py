"""在调用方事务内保存任务、节点和执行轮次。页面仍使用原有的两级结构。"""
from datetime import timezone

from psycopg.types.json import Json, Jsonb

TASK_COLUMNS = 'id,owner,task_name,project_id,status,revision,body,dev_server_id,dev_server_name,created_at,updated_at'
TASK_FIELDS = ('id', 'owner', 'name', 'project_id', 'status', 'revision', 'dev_server_id', 'dev_server_name',
               'created_at', 'updated_at', 'stages', 'dev_server_exists')
# 与 Python str.strip() 保持一致，避免数据库排序区域影响全角空格等空白字符的识别。
DOCUMENT_WHITESPACE = (' \t\n\r\v\f\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000'
                       + ''.join(map(chr, range(0x2000, 0x200b))))


def task_header(row):
    key, owner, name, project_id, state, rev, body, server, label, created, updated = row
    return body | dict(id=key, owner=owner, name=name, project_id=project_id, status=state, revision=rev,
                       dev_server_id=server, dev_server_name=label, created_at=created.astimezone(timezone.utc).isoformat(),
                       updated_at=updated.astimezone(timezone.utc).isoformat())


def list_headers(db, owner, keyword, page, page_size):
    """只为本页读取完整卡片。关键词沿用 Python casefold，兼容原有 Unicode 检索。"""
    condition_owner = 'owner=%s'
    owner_params = (owner,)
    offset = (page - 1) * page_size
    if keyword:
        needle = keyword.casefold()
        rows = db.execute(f"""SELECT id,task_name FROM t_dev_task WHERE {condition_owner}
                             ORDER BY created_at DESC,id DESC""", owner_params)
        matches = [key for key, name in rows if needle in name.casefold()]
        total = len(matches)
        condition = 'id=ANY(%s)'
        params = (matches[offset:offset + page_size],)
    else:
        total = db.execute(f'SELECT count(*) FROM t_dev_task WHERE {condition_owner}', owner_params).fetchone()[0]
        condition = 'TRUE'
        params = ()
    if offset >= total:
        return [], total
    rows = db.execute(f"""SELECT {TASK_COLUMNS} FROM t_dev_task WHERE {condition_owner} AND {condition}
                          ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s""",
                      (*owner_params, *params, page_size, 0 if keyword else offset))
    return [task_header(row) for row in rows], total


def read_document(db, owner, task_id, code, number):
    """按归属和轮次直接读取正文。旧轮次的文件名保存在节点上。"""
    return db.execute("""
        SELECT COALESCE(r.payload->>'filename',n.attributes->>'filename'),r.payload->>'document_markdown'
        FROM t_dev_task t
        LEFT JOIN t_dev_task_node n ON n.task_id=t.id AND n.parent_code='analysis' AND n.node_code=%s
        LEFT JOIN t_dev_task_node_run r ON r.task_id=n.task_id AND r.node_code=n.node_code AND r.attempt_no=%s
        WHERE t.id=%s AND t.owner=%s""", (code, number, task_id, owner)).fetchone()


def read_flow_state(db, owner, task_id):
    """只取准入字段。技术方案必须是最后一轮，其他设计沿用最近有效版本。"""
    rows = db.execute("""
        SELECT json_build_object('id',t.id,'status',t.status,'project_id',t.project_id,'dev_server_id',t.dev_server_id,
                   'repo_id',t.body->'repo_id','repo_url',t.body->>'repo_url','branch',t.body->>'branch'),
               a.status, json_build_object('dev_flows',d.attributes->'dev_flows',
                   'tech_doc_id',d.attributes->>'tech_doc_id',
                   'sandbox',json_build_object('identity',d.attributes->'sandbox'->'identity')),
               s.node_code,s.status,r.attempt_no,r.status,r.has_document
        FROM t_dev_task t
        JOIN t_dev_task_node a ON a.task_id=t.id AND a.node_code='analysis'
        JOIN t_dev_task_node d ON d.task_id=t.id AND d.node_code='development'
        LEFT JOIN t_dev_task_node s ON s.task_id=t.id AND s.parent_code=a.node_code
        LEFT JOIN LATERAL (
            SELECT attempt_no,status,has_document FROM (
                SELECT attempt_no,status,
                       coalesce(btrim(payload->>'document_markdown',%s),'')<>'' AS has_document
                FROM t_dev_task_node_run WHERE task_id=t.id AND node_code=s.node_code
            ) candidate
            WHERE s.node_code='technical' OR (status='completed' AND has_document)
            ORDER BY attempt_no DESC LIMIT 1
        ) r ON true
        WHERE t.id=%s AND t.owner=%s ORDER BY s.sort_no
    """, (DOCUMENT_WHITESPACE, task_id, owner)).fetchall()
    if not rows:
        return None
    task, analysis, development = rows[0][:3]
    steps = []
    for _, _, _, code, state, number, result, present in rows:
        if code:
            attempts = [dict(number=number, status=result, has_document=present)] if number else []
            steps.append(dict(code=code, status=state, attempts=attempts))
    task['stages'] = [dict(status=analysis, steps=steps), development]
    return task


def _node_tree(task, rows):
    nodes = {}
    children = []
    for code, parent, name, status, attrs in rows:
        nodes[code] = attrs | dict(code=code, name=name, status=status, attempts=[])
        children.append((code, parent))
    task['stages'] = []
    for code, parent in children:
        if parent is None:
            task['stages'].append(nodes[code])
        else:
            nodes[parent].setdefault('steps', []).append(nodes[code])
    return nodes


def read_flow_tree(db, owner, task_id):
    """父节点起止时间包含全部非独立轮次，只取时间和标记，不加载正文和日志。"""
    rows = db.execute("""
        SELECT n.node_code,n.parent_code,n.node_name,n.status,
               json_build_object('dev_flows',n.attributes->'dev_flows','completed_at',n.attributes->'completed_at',
                                 'reexecute_flag',n.attributes->'reexecute_flag')
        FROM t_dev_task t JOIN t_dev_task_node n ON n.task_id=t.id
        WHERE t.id=%s AND t.owner=%s ORDER BY n.sort_no
    """, (task_id, owner)).fetchall()
    if not rows:
        return None
    task = {}
    nodes = _node_tree(task, (
        (code, parent, name, status, {k: v for k, v in attrs.items() if v is not None})
        for code, parent, name, status, attrs in rows
    ))
    for code, start, end, standalone in db.execute("""
            SELECT node_code,payload->>'started_at',payload->>'finished_at',payload->'standalone'
            FROM t_dev_task_node_run WHERE task_id=%s ORDER BY node_code,attempt_no""", (task_id,)):
        nodes[code]['attempts'].append(dict(started_at=start, finished_at=end, standalone=standalone))
    return task


def read_task(db, row):
    task = task_header(row)
    nodes = _node_tree(task, db.execute("""
            SELECT node_code,parent_code,node_name,status,attributes FROM t_dev_task_node
            WHERE task_id=%s ORDER BY sort_no""", (task['id'],)))
    for code, number, status, payload in db.execute("""
            SELECT node_code,attempt_no,status,payload FROM t_dev_task_node_run
            WHERE task_id=%s ORDER BY node_code,attempt_no""", (task['id'],)):
        nodes[code]['attempts'].append(payload | dict(number=number, status=status))
    return task


def write_task(db, task, *, expected_revision=None, require_idle=False):
    """先锁定父记录。乐观锁不匹配时不写子表，启动补偿使用相同版本检查。"""
    key = task['id']
    body = Json({k: v for k, v in task.items() if k not in TASK_FIELDS})
    if expected_revision is None:
        result = db.execute(f"""INSERT INTO t_dev_task ({TASK_COLUMNS})
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
            task_name=excluded.task_name,project_id=excluded.project_id,status=excluded.status,
            revision=excluded.revision,body=excluded.body,dev_server_id=excluded.dev_server_id,
            dev_server_name=excluded.dev_server_name,created_at=excluded.created_at,updated_at=excluded.updated_at
            WHERE t_dev_task.owner=excluded.owner""",
            (key, task['owner'], task['name'], task.get('project_id'), task['status'], task['revision'], body,
             task.get('dev_server_id'), task.get('dev_server_name'), task['created_at'], task['updated_at']))
        if not result.rowcount:
            raise ValueError('任务归属冲突')
    else:
        result = db.execute("""UPDATE t_dev_task SET body=%s,status=%s,revision=%s,updated_at=%s
            WHERE id=%s AND owner=%s AND revision=%s AND (NOT %s OR status<>'running')""",
            (body, task['status'], task['revision'], task['updated_at'], key,
             task['owner'], expected_revision, require_idle))
        if not result.rowcount:
            return False

    nodes, attempts = [], []
    def collect(items, parent=None):
        for order, node in enumerate(items, 1):
            code = node['code']
            attrs = {k: v for k, v in node.items() if k not in ('steps','attempts','code','name','status')}
            nodes.append(dict(code=code, parent=parent, pos=order, name=node['name'], state=node['status'],
                              attrs=attrs, rounds=len(node['attempts'])))
            for number, attempt in enumerate(node['attempts'], 1):
                if attempt['number'] != number:
                    raise ValueError('节点轮次不连续，停止写入')
                payload = {k: v for k, v in attempt.items() if k not in ('number','status','events','last_event_id')}
                attempts.append(dict(code=code, num=number, state=attempt['status'], payload=payload))
            collect(node.get('steps', []), code)
    collect(task['stages'])
    db.execute("""INSERT INTO t_dev_task_node AS n(task_id,node_code,parent_code,sort_no,node_name,status,attributes)
        SELECT %s,code,parent,pos,name,state,attrs FROM jsonb_to_recordset(%s)
        AS x(code text,parent text,pos int,name text,state text,attrs jsonb)
        ON CONFLICT(task_id,node_code) DO UPDATE SET parent_code=excluded.parent_code,
        sort_no=excluded.sort_no,node_name=excluded.node_name,status=excluded.status,attributes=excluded.attributes
        WHERE (n.parent_code,n.sort_no,n.node_name,n.status,n.attributes) IS DISTINCT FROM
              (excluded.parent_code,excluded.sort_no,excluded.node_name,excluded.status,excluded.attributes)""",
        (key, Jsonb(nodes)))
    db.execute("""DELETE FROM t_dev_task_node WHERE task_id=%s AND NOT (node_code=ANY(%s))""",
               (key, [n['code'] for n in nodes]))
    db.execute("""DELETE FROM t_dev_task_node_run a USING jsonb_to_recordset(%s) AS x(code text,rounds int)
                  WHERE a.task_id=%s AND a.node_code=x.code AND a.attempt_no>x.rounds""", (Jsonb(nodes), key))
    if attempts:
        db.execute("""INSERT INTO t_dev_task_node_run AS a(task_id,node_code,attempt_no,status,payload)
            SELECT %s,code,num,state,payload FROM jsonb_to_recordset(%s) AS x(code text,num int,state text,payload jsonb)
            ON CONFLICT(task_id,node_code,attempt_no) DO UPDATE SET status=excluded.status,payload=excluded.payload
            WHERE (a.status,a.payload) IS DISTINCT FROM (excluded.status,excluded.payload)""", (key, Jsonb(attempts)))
    return True
