"""开发工作台的需求会话和任务归属校验。"""
from datetime import datetime, timezone

import psycopg
from fastapi import HTTPException

from app.core.exceptions import BusinessError
from app.modules.workbench.store import actor_transaction

UNSUPPORTED = '该节点当前状态不支持重新执行'
BUSY = '节点正在执行中，请等待执行完成'
TRIGGER_FAILED = '重新执行发起失败，请重试'
MESSAGE_LIMIT = 20000


def now():
    return datetime.now(timezone.utc).isoformat()


def error(status, code, message):
    return BusinessError(status, code, message)


class RequirementWorkspace:
    def __init__(self, db: psycopg.Connection):
        self.db = db

    def check_owner(self, owner, task_id):
        if not self.db.execute('SELECT 1 FROM t_dev_task WHERE id=%s AND owner=%s', (task_id, owner)).fetchone():
            raise HTTPException(404, '开发任务不存在')

    def messages(self, owner, task_id, page, size):
        self.check_owner(owner, task_id)
        total = self.db.execute('SELECT count(*) FROM t_dev_task_message WHERE requirement_id=%s',
                                (task_id,)).fetchone()[0]
        rows = self.db.execute("""SELECT id, role, content, create_time FROM t_dev_task_message
            WHERE requirement_id=%s ORDER BY create_time DESC, id DESC LIMIT %s OFFSET %s""",
                               (task_id, size, (page - 1) * size)).fetchall()
        return dict(total=total, list=[dict(id=i, role=r, content=c, createTime=t) for i, r, c, t in reversed(rows)])

    def _insert(self, task_id, role, content, timestamp):
        row = self.db.execute("""INSERT INTO t_dev_task_message(requirement_id,role,content,create_time)
            VALUES(%s,%s,%s,%s) RETURNING id""", (task_id, role, content, timestamp))
        return dict(id=row.fetchone()[0], role=role, content=content, createTime=timestamp)

    def send(self, owner, task_id, content):
        self.check_owner(owner, task_id)
        content = (content or '').strip()
        if not content:
            raise error(400, 'EMPTY_MESSAGE', '请输入内容')
        if len(content) > MESSAGE_LIMIT or '\0' in content:
            raise error(400, 'INVALID_MESSAGE', f'消息最多 {MESSAGE_LIMIT} 字且不能包含空字符')
        with actor_transaction(self.db, owner):
            return self._insert(task_id, 'user', content, now())

    def instruction(self, task_id):
        rows = self.db.execute("""SELECT content FROM t_dev_task_message
            WHERE requirement_id=%s AND role='user' ORDER BY create_time DESC, id DESC LIMIT 50""", (task_id,))
        return '\n\n'.join(reversed([row[0] for row in rows]))[-MESSAGE_LIMIT:]

    def record_start(self, task_id, node, timestamp):
        return self._insert(task_id, 'system', '已发起重新执行：' + node['name'], timestamp)
