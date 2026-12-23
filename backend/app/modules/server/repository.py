"""服务器配置查询。"""
from sqlalchemy import func, select, text

from app.modules.server.models import ExecutionServer


def lock_configuration(db):
    db.execute(text('SELECT pg_advisory_xact_lock(760014001)'))


class ServerRepository:
    def get(self, db, record_id):
        return db.get(ExecutionServer, record_id, populate_existing=True)

    def list(self, db, keyword, status, page, page_size):
        conditions = []
        if keyword and keyword.strip():
            conditions.append(ExecutionServer.name.icontains(keyword.strip(), autoescape=True))
        if status is not None:
            conditions.append(ExecutionServer.status == status)
        total = db.scalar(select(func.count()).select_from(ExecutionServer).where(*conditions))
        rows = db.scalars(select(ExecutionServer).where(*conditions)
                          .order_by(ExecutionServer.name.collate('zh-x-icu'), ExecutionServer.id)
                          .offset((page - 1) * page_size).limit(page_size))
        return list(rows), total

    def options(self, db):
        return list(db.scalars(select(ExecutionServer).where(ExecutionServer.status == 1)
                               .order_by(ExecutionServer.updated_at.desc(), ExecutionServer.id.desc())))
