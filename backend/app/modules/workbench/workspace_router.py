"""需求工作区。requirementId 使用开发工作台已有任务编号。"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.response import ok
from app.modules.workbench.router import PromptDefaults, Service, User, execution_context, require_deploy
from app.modules.workbench.workspace import MESSAGE_LIMIT

router = APIRouter(prefix='/requirement/{requirementId}', tags=['开发工作台需求工作区'])


class MessageInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    content: str | None = None


class ReexecuteInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    instruction: str = Field(max_length=MESSAGE_LIMIT, pattern=r'^[^\x00]*$')


@router.get('/messages')
def list_messages(requirementId: str, user: User, tasks: Service,
                  page: int = Query(1, ge=1, le=2147483647), size: int = Query(50, ge=1, le=100)):
    return ok(tasks.messages(user, requirementId, page, size))


@router.post('/messages')
async def send_message(requirementId: str, body: MessageInput, user: User, tasks: Service):
    return ok(tasks.workspace.send(user, requirementId, body.content))


@router.get('/flow-nodes')
def flow_nodes(requirementId: str, user: User, tasks: Service):
    return ok(tasks.flow_tree(user, requirementId))


@router.post('/flow-nodes/{nodeId}/reexecute')
async def reexecute(request: Request, requirementId: str, nodeId: str, user: User, tasks: Service, defaults: PromptDefaults,
                    body: ReexecuteInput | None = None, confirm_release: bool = False, db: Session = Depends(get_db)):
    if nodeId == 'release':
        require_deploy(request)

    async def credential(task):
        return await run_in_threadpool(execution_context, db, task, tasks.config)

    return ok(await tasks.reexecute(user, requirementId, nodeId, credential, confirm_release, defaults=defaults,
                                    instruction=body.instruction if body is not None else None))
