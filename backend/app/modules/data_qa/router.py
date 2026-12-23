"""智能问数接口。首次发送才创建会话，发送和重试均返回可轮询的消息。"""
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from app.core.checkpoint_schema import delete_conversation_threads
from app.agent_engine.telemetry import recorded_background
from app.core.database import get_db
from app.core.dependencies import get_current_user_id, get_orchestrator_agent
from app.core.response import ok
from app.modules.data_qa.schemas import (
    ClearResult, ConversationDetail,
    MessageDetail, Result, SendMessage, Turn,
)
from app.modules.data_qa.service import DataQaService, conversation_prefix, generate_reply

router = APIRouter(prefix="/data-qa", tags=["智能问数"])
ResourceId = Annotated[int, Path(gt=0, le=2147483647)]


def get_service(user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    return DataQaService(db, user_id)


Service = Annotated[DataQaService, Depends(get_service)]


def schedule(turn: Turn, service: DataQaService, graph, background: BackgroundTasks):
    sessions = sessionmaker(bind=service.db.get_bind(), expire_on_commit=False)
    background.add_task(recorded_background(generate_reply), sessions, graph, service.user_id, turn)
    return ok(turn)


@router.get("/conversation", response_model=Result[ConversationDetail], summary="当前用户的问答记录，每页 50 条")
def get_conversation(service: Service, before_id: int | None = Query(None, gt=0, le=2147483647)):
    return ok(service.detail(before_id))


@router.post("/messages", status_code=202, response_model=Result[Turn], summary="首问创建会话或继续提问")
def send_message(payload: SendMessage, service: Service, background: BackgroundTasks, graph=Depends(get_orchestrator_agent)):
    return schedule(service.send(payload), service, graph, background)


@router.get("/messages/{mid}", response_model=Result[MessageDetail], summary="查询消息及回复状态")
def get_message(mid: ResourceId, service: Service):
    return ok(service.message(mid))


@router.post("/messages/{mid}/retry", status_code=202, response_model=Result[Turn],
             summary="原位重试失败的回复")
def retry_reply(mid: ResourceId, service: Service, background: BackgroundTasks,
                graph=Depends(get_orchestrator_agent)):
    return schedule(service.retry(mid), service, graph, background)


@router.delete("/conversation/messages", response_model=Result[ClearResult], summary="清空当前用户对话")
async def clear_messages(service: Service, graph=Depends(get_orchestrator_agent)):
    cid = await run_in_threadpool(service.clear)
    if cid is not None and graph.checkpointer:
        await delete_conversation_threads(graph.checkpointer, conversation_prefix(service.user_id, cid))
    return ok({"cleared": cid is not None})
