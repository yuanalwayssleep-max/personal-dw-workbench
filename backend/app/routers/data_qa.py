"""智能问数接口。首次发送才创建会话，发送和重试均返回可轮询的消息。"""
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.dependencies import get_current_user_id, get_data_qa_graph
from app.core.response import ok
from app.schemas.data_qa import (
    Conversation, ConversationDetail, ConversationList, DeletedConversation,
    MessageDetail, RenameConversation, Result, SendMessage, Turn,
)
from app.services.data_qa_service import DataQaService, generate_reply

router = APIRouter(prefix="/data-qa", tags=["智能问数"])
ResourceId = Annotated[int, Path(gt=0, le=2147483647)]


def get_service(user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    return DataQaService(db, user_id)


Service = Annotated[DataQaService, Depends(get_service)]


def schedule(turn: Turn, service: DataQaService, graph, background: BackgroundTasks):
    sessions = sessionmaker(bind=service.db.get_bind(), expire_on_commit=False)
    background.add_task(generate_reply, sessions, graph, service.user_id, turn)
    return ok(turn)


@router.get("/conversations", response_model=Result[ConversationList], summary="搜索当前用户最近的 50 条会话")
def list_conversations(service: Service, keyword: str | None = None):
    return ok({"items": service.conversations(keyword)})


@router.get("/conversations/{id}", response_model=Result[ConversationDetail], summary="查看会话和全部消息")
def get_conversation(id: ResourceId, service: Service):
    return ok(service.detail(id))


@router.post("/messages", status_code=202, response_model=Result[Turn], summary="首问创建会话或继续提问")
def send_message(payload: SendMessage, service: Service, background: BackgroundTasks, graph=Depends(get_data_qa_graph)):
    return schedule(service.send(payload), service, graph, background)


@router.get("/conversations/{id}/messages/{mid}", response_model=Result[MessageDetail], summary="查询消息及回复状态")
def get_message(id: ResourceId, mid: ResourceId, service: Service):
    return ok(service.message(id, mid))


@router.post("/conversations/{id}/messages/{mid}/retry", status_code=202, response_model=Result[Turn],
             summary="原位重试失败的回复")
def retry_reply(id: ResourceId, mid: ResourceId, service: Service, background: BackgroundTasks,
                graph=Depends(get_data_qa_graph)):
    return schedule(service.retry(id, mid), service, graph, background)


@router.put("/conversations/{id}/title", response_model=Result[Conversation], summary="重命名会话")
def rename_conversation(id: ResourceId, payload: RenameConversation, service: Service):
    return ok(service.rename(id, payload.title))


@router.delete("/conversations/{id}", response_model=Result[DeletedConversation], summary="删除会话及全部消息")
def delete_conversation(id: ResourceId, service: Service):
    service.delete(id)
    return ok({"id": id})
