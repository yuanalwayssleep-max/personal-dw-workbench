"""开发工作台的用户手动开发流程，reqId 为开发任务卡片 ID。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.response import ok
from app.modules.prompt.service import workbench_defaults
from app.modules.workbench.router import Service, User
from app.workflow.development import BUSY, blocked, get_flows
from app.modules.workbench.flow_context import resolve_context
from app.modules.workbench.workspace import error

router = APIRouter(prefix='/dev-flow/task', tags=['代码开发子流程'])
Kind = Literal['DEV_PREPARE', 'CODING', 'SELF_CHECK']


class Trigger(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reqId: str = Field(min_length=1, max_length=64)
    taskType: Kind


@router.post('/trigger')
async def trigger(body: Trigger, user: User, tasks: Service, db: Session = Depends(get_db)):
    task = await run_in_threadpool(tasks.snapshot, user, body.reqId)
    if task['status'] == 'running':
        raise error(409, 'FLOW_BUSY', BUSY)
    context = await run_in_threadpool(resolve_context, db, task, tasks.config, check_only=body.taskType != 'DEV_PREPARE')
    # 仅编码节点需要模型提示词，在最终版本检查前完成查询，后台任务不持有业务库连接。
    prompt = None
    if body.taskType == 'CODING':
        prompt = task.get('prompt_templates', {}).get('development')
        if prompt is None:
            defaults = await run_in_threadpool(workbench_defaults, db)
            prompt = defaults['development']
    return ok(tasks.dev_flow.trigger(task, body.taskType, context, coding_prompt=prompt))


@router.get('/latest')
def latest(reqId: str, taskType: Kind, user: User, tasks: Service):
    return ok(tasks.dev_flow.latest(user, reqId, taskType))


@router.get('/status')
def status(reqId: str, user: User, tasks: Service, db: Session = Depends(get_db)):
    task = tasks.flow_state(user, reqId)
    missing = None
    try:
        context = resolve_context(db, task, tasks.config, check_only=True)
    except HTTPException as exc:
        missing = exc.detail['message']
    result = {}
    for item in get_flows(task):
        kind = item['taskType']
        reason = missing or blocked(task, kind, context.tech_id)
        if (not reason and kind != 'DEV_PREPARE' and
                task['stages'][1].get('sandbox', {}).get('identity') != context.sandbox.identity):
            reason = '项目沙箱配置已变化，请重新准备'
        result[kind] = dict(taskId=item['taskId'], status=item['status'], canTrigger=not reason, disabledReason=reason)
    return ok(result)


@router.get('/log')
def log(user: User, tasks: Service, taskId: int = Query(gt=0, le=2**63-1),
        offset: int = Query(0, ge=0, le=2**63-1)):
    return ok(tasks.dev_flow.artifact(user, taskId, offset))


@router.get('/diff')
def diff(user: User, tasks: Service, taskId: int = Query(gt=0, le=2**63-1)):
    return ok(tasks.dev_flow.artifact(user, taskId))
