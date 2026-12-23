from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from .models import ModelLog


def save(engine, values):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.actor_id', :actor, true)"), {"actor": values["created_by"]})
        conn.execute(insert(ModelLog).values(**values).on_conflict_do_nothing())


def expire_batch(engine):
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.model_log_retention_days)
    expired = (select(ModelLog.request_id).where(ModelLog.created_at < cutoff)
               .order_by(ModelLog.created_at).limit(settings.model_log_cleanup_batch_size)
               .with_for_update(skip_locked=True))
    with engine.begin() as conn:
        return conn.execute(delete(ModelLog).where(ModelLog.request_id.in_(expired))).rowcount
