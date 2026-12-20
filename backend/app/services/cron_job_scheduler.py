"""单进程内存调度器；按任务主键防重入，不补偿错过的触发。"""
import logging
from datetime import datetime
from threading import Lock, RLock
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.jobstores.base import JobLookupError
from sqlalchemy import select, update, or_
from app.models.scheduled_task import TaskConfig, CronJob
from app.services.task_cron import cron_trigger
from app.services.task_executor import TaskExecutor, ExecutionFailure

logger = logging.getLogger(__name__)


class CronJobScheduler:
    def __init__(self, sessions, timezone='Asia/Shanghai', executor=None):
        self.sessions = sessions
        self.timezone = timezone
        self.executor = executor or TaskExecutor()
        self.scheduler = BackgroundScheduler(timezone=timezone,
            executors={'default': ThreadPoolExecutor(10)},
            job_defaults={'coalesce': True, 'max_instances': 2, 'misfire_grace_time': 1})
        self.config_lock = RLock()
        self.running_lock = Lock()
        self.running = set()

    def start(self):
        with self.config_lock:
            self.scheduler.start(paused=True)
            with self.sessions() as db:
                ids = list(db.scalars(select(CronJob.id).where(CronJob.status == 1)))
            for job_id in ids:
                self.refresh(job_id)
            self.scheduler.resume()

    def refresh(self, job_id):
        with self.config_lock:
            key = str(job_id)
            try:
                self.scheduler.remove_job(key)
            except JobLookupError:
                pass
            with self.sessions() as db:
                row = db.get(CronJob, job_id)
                if row is None or row.status == 0:
                    return
                trigger = cron_trigger(row.cron_expr, self.timezone)
            self.scheduler.add_job(self.fire, trigger=trigger, args=[job_id], id=key, replace_existing=True)

    def record(self, job_id, triggered_at, status, error=None):
        with self.sessions() as db:
            # 较早执行晚结束时，不覆盖后一次触发已经记录的SKIP或结果。
            db.execute(update(CronJob).where(CronJob.id == job_id,
                or_(CronJob.last_exec_time.is_(None), CronJob.last_exec_time <= triggered_at)).values(
                    last_exec_time=triggered_at, last_exec_status=status,
                    last_error=error[:1000] if error else None))
            db.commit()

    def fire(self, job_id):
        triggered_at = datetime.utcnow()
        with self.config_lock:
            with self.sessions() as db:
                job = db.get(CronJob, job_id)
                if job is None or job.status != 1:
                    return
                task = db.get(TaskConfig, job.task_id)
                if task is None or task.status != 1:
                    return
                snapshot = {key: getattr(task, key) for key in
                    ('id', 'task_type', 'datasource_url', 'sql_text', 'fetch_url')}
            with self.running_lock:
                if snapshot['id'] in self.running:
                    self.record(job_id, triggered_at, 'SKIP', '上次执行尚未结束，本次已跳过')
                    return
                self.running.add(snapshot['id'])
        try:
            self.executor.execute(snapshot)
            self.record(job_id, triggered_at, 'SUCCESS')
        except Exception as exc:
            logger.warning('定时任务执行失败 job_id=%s error=%s', job_id, type(exc).__name__)
            message = str(exc) if isinstance(exc, ExecutionFailure) else '任务执行失败'
            self.record(job_id, triggered_at, 'FAIL', message)
        finally:
            with self.running_lock:
                self.running.discard(snapshot['id'])

    def close(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)
