"""每次领取、续期、结算均为短事务。数据库约束确保所有 API 进程共用三个执行位置。"""
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select, update

from app.modules.image.pull_models import PullItem, PullTask

CONCURRENCY = 3
LEASE = timedelta(seconds=45)


@dataclass(frozen=True)
class Claim:
    item_id: int
    server_id: int
    key: str
    image: str
    token: str


def db_time():
    return func.timezone('UTC', func.clock_timestamp())


class PullQueue:
    def __init__(self, sessions):
        self.sessions = sessions

    def claim(self, slot: int) -> Claim | None:
        with self.sessions() as db, db.begin():
            if not db.scalar(select(func.pg_try_advisory_xact_lock(760032000 + slot))):
                return None
            # 只有持有者失联并超过租约后才重领。其他实例启动不影响在途任务。
            item = db.scalar(select(PullItem).where(PullItem.slot == slot).with_for_update())
            if item is None:
                item = db.scalar(select(PullItem).where(PullItem.status == 'queued')
                                 .order_by(PullItem.id).limit(1).with_for_update(skip_locked=True))
            if item is None:
                return None
            now = db.scalar(select(db_time()))
            if item.lease_until and item.lease_until > now:
                return None
            task = db.get(PullTask, item.task_id, with_for_update=True)
            item.status, item.slot, item.started_at = 'running', slot, now
            item.lease_token, item.lease_until = uuid4().hex, now + LEASE
            task.status = 'running'
            task.started_at = task.started_at or now
            return Claim(item.id, task.server_id, item.image_key, item.image_name, item.lease_token)

    def renew(self, claim: Claim):
        with self.sessions() as db, db.begin():
            result = db.execute(update(PullItem).where(
                PullItem.id == claim.item_id, PullItem.lease_token == claim.token,
                PullItem.lease_until > db_time()
            ).values(lease_until=db_time() + LEASE))
            return result.rowcount == 1

    def finish(self, claim: Claim, result: dict | None):
        """令牌已改变时丢弃过期回写。正常停机时把未完成项重新排队。"""
        with self.sessions() as db, db.begin():
            item = db.scalar(select(PullItem).where(PullItem.id == claim.item_id,
                             PullItem.lease_token == claim.token).with_for_update())
            if item is None:
                return False
            task = db.get(PullTask, item.task_id, with_for_update=True)
            item.slot = item.lease_token = item.lease_until = None
            now = db.scalar(select(db_time()))
            if result is None:
                item.status, item.started_at = 'queued', None
            else:
                item.status = 'success' if result['success'] else 'failed'
                item.message = result['message'].replace('\0', '')[:500]
                item.sync_warning = result.get('syncWarning')
                item.finished_at = now
                item.duration_ms = max(0, int((now - item.started_at).total_seconds() * 1000))
            db.flush()
            states = set(db.scalars(select(PullItem.status).where(PullItem.task_id == task.id)))
            if states == {'queued'}:
                task.status, task.started_at = 'queued', None
            elif states.isdisjoint({'queued', 'running'}):
                task.status = 'partial_failed' if len(states) > 1 else states.pop()
                task.finished_at = now
            return True
