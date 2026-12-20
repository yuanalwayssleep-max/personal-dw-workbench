"""任务和定时策略CRUD、最近执行结果查询及调度注册同步。"""
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.models.scheduled_task import TaskConfig, CronJob


def get_row(db, model, record_id, lock=False):
    stmt = select(model).where(model.id == record_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(stmt)
    if row is None:
        raise HTTPException(404, '任务配置不存在' if model is TaskConfig else '定时任务不存在')
    return row


def task_data(row, detail=False):
    result = dict(id=row.id, taskName=row.task_name, taskType=row.task_type, status=row.status,
        description=row.description, createTime=row.create_time, updateTime=row.update_time)
    if detail:
        result.update(datasourceUrl=row.datasource_url, sqlText=row.sql_text,
            fetchUrl=row.fetch_url, httpMethod=row.http_method)
    return result


def job_data(row, task_name):
    return dict(id=row.id, jobName=row.job_name, taskId=row.task_id, taskName=task_name,
        cronExpr=row.cron_expr, status=row.status, lastExecTime=row.last_exec_time,
        lastExecStatus=row.last_exec_status, lastError=row.last_error,
        createTime=row.create_time, updateTime=row.update_time)


class TaskConfigService:
    def list(self, db, keyword, page, size):
        stmt = select(TaskConfig)
        if keyword and keyword.strip():
            stmt = stmt.where(TaskConfig.task_name.icontains(keyword.strip(), autoescape=True))
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        recent = select(CronJob.task_id, CronJob.last_exec_time, CronJob.last_exec_status, CronJob.last_error,
            func.row_number().over(partition_by=CronJob.task_id,
                order_by=(CronJob.last_exec_time.desc().nulls_last(), CronJob.id.desc())).label('rank')).subquery()
        rows = db.execute(stmt.add_columns(recent.c.last_exec_time, recent.c.last_exec_status, recent.c.last_error)
            .outerjoin(recent, (recent.c.task_id == TaskConfig.id) & (recent.c.rank == 1))
            .order_by(TaskConfig.create_time.desc(), TaskConfig.id.desc())
            .offset((page - 1) * size).limit(size))
        return {'list': [dict(**task_data(row), lastExecTime=time, lastExecStatus=status, lastError=error)
            for row, time, status, error in rows], 'total': total}

    def options(self, db):
        return [{'id': row.id, 'taskName': row.task_name} for row in db.scalars(
            select(TaskConfig).where(TaskConfig.status == 1).order_by(TaskConfig.task_name))]

    def get(self, db, task_id):
        row = get_row(db, TaskConfig, task_id)
        result = task_data(row, detail=True)
        recent = db.scalar(select(CronJob).where(CronJob.task_id == task_id,
            CronJob.last_exec_time.is_not(None)).order_by(CronJob.last_exec_time.desc(), CronJob.id.desc()).limit(1))
        result.update(lastExecTime=recent.last_exec_time if recent else None,
            lastExecStatus=recent.last_exec_status if recent else None, lastError=recent.last_error if recent else None)
        return result

    def save(self, db, payload, editing=False):
        row = get_row(db, TaskConfig, payload.id, lock=True) if editing else TaskConfig()
        name_conflict = select(TaskConfig.id).where(TaskConfig.task_name == payload.task_name)
        if editing:
            name_conflict = name_conflict.where(TaskConfig.id != row.id)
        if db.scalar(name_conflict) is not None:
            raise HTTPException(409, '任务名称已存在')
        for key, value in payload.model_dump(exclude={'id'}).items():
            setattr(row, key, value)
        row.update_time = datetime.utcnow()
        db.add(row)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if getattr(exc.orig, 'pgcode', None) == '23505':
                raise HTTPException(409, '任务名称已存在') from None
            raise
        return {'id': row.id}

    def status(self, db, task_id, status):
        row = get_row(db, TaskConfig, task_id, lock=True)
        row.status, row.update_time = status, datetime.utcnow()
        db.commit()

    def remove(self, db, task_id):
        row = get_row(db, TaskConfig, task_id, lock=True)
        if db.scalar(select(CronJob.id).where(CronJob.task_id == task_id).limit(1)) is not None:
            raise HTTPException(409, '该任务已被定时任务关联，请先解除关联')
        db.delete(row)
        db.commit()


class CronJobService:
    def __init__(self, scheduler):
        self.scheduler = scheduler

    def list(self, db, page, size):
        total = db.scalar(select(func.count()).select_from(CronJob))
        rows = db.execute(select(CronJob, TaskConfig.task_name).join(TaskConfig)
            .order_by(CronJob.create_time.desc(), CronJob.id.desc()).offset((page - 1) * size).limit(size))
        return {'list': [job_data(row, name) for row, name in rows], 'total': total}

    def get(self, db, job_id):
        row = get_row(db, CronJob, job_id)
        return job_data(row, get_row(db, TaskConfig, row.task_id).task_name)

    def save(self, db, payload, editing=False):
        with self.scheduler.config_lock:
            row = get_row(db, CronJob, payload.id, lock=True) if editing else CronJob()
            task = get_row(db, TaskConfig, payload.task_id, lock=True)
            if task.status == 0 and (not editing or row.task_id != task.id):
                raise HTTPException(400, '请选择已启用的任务配置')
            for key, value in payload.model_dump(exclude={'id'}).items():
                setattr(row, key, value)
            row.update_time = datetime.utcnow()
            db.add(row)
            db.commit()
            self.scheduler.refresh(row.id)
            return {'id': row.id}

    def status(self, db, job_id, status):
        with self.scheduler.config_lock:
            row = get_row(db, CronJob, job_id, lock=True)
            row.status, row.update_time = status, datetime.utcnow()
            db.commit()
            self.scheduler.refresh(job_id)

    def remove(self, db, job_id):
        with self.scheduler.config_lock:
            row = get_row(db, CronJob, job_id, lock=True)
            db.delete(row)
            db.commit()
            self.scheduler.refresh(job_id)
