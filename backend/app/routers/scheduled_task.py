"""任务配置与定时策略接口，路由同时挂载文档路径和现有v1前缀。"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.response import ok
from app.schemas.scheduled_task import TaskCreate, TaskEdit, StatusUpdate, CronCreate, CronEdit
from app.services.scheduled_task_service import TaskConfigService, CronJobService

router = APIRouter(tags=['scheduled-task'])
tasks = TaskConfigService()


def jobs(request: Request):
    scheduler = getattr(request.app.state, 'cron_scheduler', None)
    if scheduler is None:
        raise HTTPException(503, '定时任务服务尚未就绪')
    return CronJobService(scheduler)


@router.get('/task-config/list')
def task_list(keyword: str | None = None, page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return ok(tasks.list(db, keyword, page, size))


@router.get('/task-config/enabled-options')
def enabled_options(db: Session = Depends(get_db)):
    return ok(tasks.options(db))


@router.post('/task-config/create')
def create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    return ok(tasks.save(db, payload))


@router.put('/task-config/update')
def edit_task(payload: TaskEdit, db: Session = Depends(get_db)):
    tasks.save(db, payload, editing=True)
    return ok(None)


@router.get('/task-config/{task_id}')
def task_detail(task_id: int, db: Session = Depends(get_db)):
    return ok(tasks.get(db, task_id))


@router.put('/task-config/{task_id}/status')
def task_status(task_id: int, payload: StatusUpdate, db: Session = Depends(get_db)):
    tasks.status(db, task_id, payload.status)
    return ok(None)


@router.delete('/task-config/{task_id}')
def delete_task(task_id: int, db: Session = Depends(get_db)):
    tasks.remove(db, task_id)
    return ok(None)


@router.get('/cron-job/list')
def job_list(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), service=Depends(jobs)):
    return ok(service.list(db, page, size))


@router.post('/cron-job/create')
def create_job(payload: CronCreate, db: Session = Depends(get_db), service=Depends(jobs)):
    return ok(service.save(db, payload))


@router.put('/cron-job/update')
def edit_job(payload: CronEdit, db: Session = Depends(get_db), service=Depends(jobs)):
    service.save(db, payload, editing=True)
    return ok(None)


@router.get('/cron-job/{job_id}')
def job_detail(job_id: int, db: Session = Depends(get_db), service=Depends(jobs)):
    return ok(service.get(db, job_id))


@router.put('/cron-job/{job_id}/status')
def job_status(job_id: int, payload: StatusUpdate, db: Session = Depends(get_db), service=Depends(jobs)):
    service.status(db, job_id, payload.status)
    return ok(None)


@router.delete('/cron-job/{job_id}')
def delete_job(job_id: int, db: Session = Depends(get_db), service=Depends(jobs)):
    service.remove(db, job_id)
    return ok(None)
