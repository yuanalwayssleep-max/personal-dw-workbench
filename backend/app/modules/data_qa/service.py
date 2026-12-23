"""智能问数。短事务先保存问题，再由后台任务在事务外调用 LangGraph。"""
import asyncio
from hashlib import sha256
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.agent_engine.context import HISTORY_PAIRS, chat_history
from app.agent_engine.telemetry import source
from app.core.logging import get_logger, log_execution
from app.agents.orchestrator_agent import ChatState, conversation
from app.modules.data_qa.attachments import AttachmentService, remove_files
from app.modules.data_qa.models import QaAttachment, QaConversation, QaMessage
from app.modules.data_qa.schemas import ConversationDetail, Message, MessageDetail, SendMessage, Turn

logger = get_logger(__name__)
REPLY_TIMEOUT = 120


def now() -> datetime:
    return datetime.now(timezone.utc)


def cutoff(stamp: datetime) -> datetime:
    return stamp - timedelta(seconds=REPLY_TIMEOUT + 10)


def recover_expired(db, stamp, limit):
    # 与重试保持同一加锁顺序。锁定会话后再次核对时间，避免回收新轮次。
    pending = (QaMessage.status == 'pending', QaMessage.updated_at <= cutoff(stamp))
    ids = db.scalars(select(QaConversation.id).where(QaConversation.id.in_(
        select(QaMessage.conversation_id).where(*pending)
    )).order_by(QaConversation.id).limit(limit).with_for_update(skip_locked=True)).all()
    if not ids:
        return 0
    return db.execute(update(QaMessage).where(QaMessage.conversation_id.in_(ids), *pending)
                      .values(status='failed', updated_at=stamp)).rowcount


def expired(message: QaMessage) -> bool:
    # 服务异常退出时可能来不及回写失败。额外留出落库时间，到期后允许用户原位重试。
    return message.status == "pending" and message.updated_at <= cutoff(now())


def message_view(message: QaMessage) -> Message:
    view = Message.model_validate(message)
    if expired(message):
        view.status = "failed"
    return view


class DataQaService:
    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id
        self.attachments = AttachmentService(db, user_id)

    def _current(self, *, lock: bool = False) -> QaConversation | None:
        query = select(QaConversation).where(QaConversation.user_id == self.user_id)
        return self.db.scalar(query.with_for_update() if lock else query)

    def _conversation(self, *, lock: bool = False) -> QaConversation:
        row = self._current(lock=lock)
        if row is None:
            raise HTTPException(404, "会话不存在")
        return row

    def _message(self, cid: int, mid: int) -> QaMessage:
        row = self.db.scalar(select(QaMessage).where(QaMessage.conversation_id == cid, QaMessage.id == mid).execution_options(populate_existing=True))
        if row is None:
            raise HTTPException(404, "消息不存在")
        return row

    def detail(self, before_id: int | None = None) -> ConversationDetail:
        conversation = self._current()
        if conversation is None:
            return ConversationDetail(messages=[])
        query = select(QaMessage).where(QaMessage.conversation_id == conversation.id)
        # 重试较早的回复时，待回复消息可能不在首屏。
        pending = self.db.scalar(query.where(QaMessage.status == "pending")) if before_id is None else None
        if before_id is not None:
            query = query.where(QaMessage.id < before_id)
        rows = self.db.scalars(query.order_by(QaMessage.id.desc()).limit(51)).all()
        messages = [message_view(row) for row in reversed(rows[:50])]
        self.attachments.decorate([m for m in messages if m.role == "user"])
        return ConversationDetail(conversation=conversation, has_more=len(rows) > 50,
                                  pending_id=pending.id if pending and not expired(pending) else None,
                                  messages=messages)

    def message(self, mid: int) -> MessageDetail:
        conversation = self._conversation()
        message = message_view(self._message(conversation.id, mid))
        self.attachments.decorate([message])
        tip = message.attachmentTip
        if message.role == "assistant":
            message.attachmentTip = ""
        return MessageDetail(conversation=conversation, message=message, attachmentTip=tip)

    def clear(self) -> int | None:
        conversation = self._current(lock=True)
        if conversation is None:
            return None
        # 级联删除旧消息，后续首问使用新编号，避免清理检查点时误删新回复。
        cid = conversation.id
        keys = self.db.scalars(select(QaAttachment.storage_path).join(QaMessage).where(
            QaMessage.conversation_id == cid, QaAttachment.user_id == self.user_id)).all()
        self.db.delete(conversation)
        self.db.commit()
        remove_files(keys)
        return cid

    def _ensure_idle(self, cid: int) -> None:
        pending = self.db.scalar(select(QaMessage).where(
            QaMessage.conversation_id == cid, QaMessage.status == "pending",
        ))
        if pending is None:
            return
        if not expired(pending):
            raise HTTPException(409, "该会话正在回复，请稍后再试")
        pending.status = "failed"
        pending.updated_at = now()
        self.db.flush()

    def send(self, payload: SendMessage) -> Turn:
        conversation = self._current(lock=True)
        if conversation is None:
            # 并发首问由唯一约束裁决，等待首个事务提交后再检查 pending。
            self.db.execute(insert(QaConversation).values(user_id=self.user_id, title="智能问答", created_at=now())
                            .on_conflict_do_nothing(index_elements=[QaConversation.user_id]))
            conversation = self._conversation(lock=True)
        self._ensure_idle(conversation.id)
        stamp = now()
        question = QaMessage(conversation_id=conversation.id, role="user", content=payload.content,
                             status="completed", created_at=stamp, updated_at=stamp)
        self.db.add(question)
        self.db.flush()
        self.attachments.bind(payload.attachmentIds, question.id)
        reply = QaMessage(conversation_id=conversation.id, role="assistant", reply_to_id=question.id,
                          status="pending", created_at=stamp, updated_at=stamp)
        self.db.add(reply)
        return self._commit_turn(conversation, question, reply)

    def retry(self, mid: int) -> Turn:
        conversation = self._conversation(lock=True)
        cid = conversation.id
        reply = self._message(cid, mid)
        if reply.role != "assistant" or (reply.status != "failed" and not expired(reply)):
            raise HTTPException(409, "只能重试失败的回复")
        self._ensure_idle(cid)
        question = self._message(cid, reply.reply_to_id)
        reply.status = "pending"
        reply.updated_at = now()
        return self._commit_turn(conversation, question, reply)

    def _commit_turn(self, conversation: QaConversation, question: QaMessage, reply: QaMessage) -> Turn:
        access = self.db.info.get('access')
        if question.content.lstrip().startswith('/code_agent ') and access is not None:
            if not access.allows('agent.code'):
                raise HTTPException(403, '没有代码任务执行权限')
        conversation.updated_at = reply.updated_at
        self.db.flush()
        turn = Turn(conversation=conversation, question=question, reply=reply)
        self.attachments.decorate([turn.question])
        turn.attachmentTip = turn.question.attachmentTip
        self.db.commit()
        return turn

    def _history(self, turn: Turn) -> list[dict[str, str]]:
        # 重试旧问题时排除其后的消息，按整对截取近期历史，不把失败占位发给模型。
        question = aliased(QaMessage)
        reply = aliased(QaMessage)
        rows = self.db.execute(
            select(question.content, reply.content)
            .join(reply, reply.reply_to_id == question.id)
            .where(question.conversation_id == turn.conversation.id, question.id < turn.question.id,
                   question.role == "user", reply.status == "completed",
                   reply.agent_name.is_distinct_from("code_agent"))
            .order_by(question.id.desc()).limit(HISTORY_PAIRS)
        )
        return chat_history(rows)

    def graph_input(self, turn: Turn) -> ChatState | None:
        current = self._current()
        if current is None or current.id != turn.conversation.id:
            return None
        reply = self._message(turn.conversation.id, turn.reply.id)
        if reply.status != 'pending' or reply.updated_at != turn.reply.updated_at or expired(reply):
            return None
        return ChatState(conversation_id=turn.conversation.id, user_id=self.user_id, history=self._history(turn),
                         question=turn.question.content)

    def finish(self, turn: Turn, result: ChatState | None) -> str:
        # 与发送、重试、删除按同一顺序加锁。已删除或已开始新一轮重试时丢弃迟到的结果。
        conversation = self.db.scalar(select(QaConversation).where(
            QaConversation.id == turn.conversation.id, QaConversation.user_id == self.user_id,
        ).with_for_update())
        if conversation is None:
            return 'discarded'
        reply = self._message(conversation.id, turn.reply.id)
        if reply.status != "pending" or reply.updated_at != turn.reply.updated_at:
            return 'discarded'
        if result is not None and not expired(reply):
            if turn.question.attachments:
                self.db.execute(update(QaAttachment).where(
                    QaAttachment.message_id == turn.question.id, QaAttachment.user_id == self.user_id,
                    QaAttachment.file_type == "image",
                ).values(vision_skipped=result.get("vision_skipped", False)))
            reply.content = result["answer"]
            reply.agent_name = result["agent_name"]
            reply.status = "completed"
        else:
            reply.status = "failed"
        conversation.updated_at = reply.updated_at = now()
        status = reply.status
        self.db.commit()
        return status


def conversation_prefix(user_id: str, cid: int) -> str:
    owner = sha256(str(user_id).encode()).hexdigest()
    return f"data-qa:{owner}:{cid}:"


async def generate_reply(sessions: sessionmaker, graph, user_id: str, turn: Turn) -> None:
    """后台任务使用独立短会话。日志只写消息编号和错误类别，不记录用户输入或模型凭据。"""
    def load():
        with sessions() as db:
            service = DataQaService(db, user_id)
            state = service.graph_input(turn)
            if state is not None and turn.question.attachments:
                state["has_attachments"] = True
                return state, {"context": service.attachments.context(turn.question.id)}
            return state, {}

    def persist(result):
        with sessions() as db:
            return DataQaService(db, user_id).finish(turn, result)

    context = ('data_qa', turn.reply.id, turn.reply.updated_at.isoformat(), 'reply')
    log_execution(*context, 'running')
    state = result = None
    # 历史由业务表按完整问答对裁剪，不能在重试时再载入同一线程的旧状态。
    thread = (conversation_prefix(user_id, turn.conversation.id)
              + f"{turn.reply.id}:{turn.reply.updated_at.isoformat()}")
    try:
        state, options = await run_in_threadpool(load)
        if state is not None:
            with source("data_qa", turn.reply.id, conversation_id=turn.conversation.id, turn_id=turn.question.id):
                result = await asyncio.wait_for(conversation(graph, state, thread, **options), timeout=REPLY_TIMEOUT)
    except Exception as exc:
        logger.warning("问数回复 %s 失败，错误类型 %s", turn.reply.id, type(exc).__name__)
    finally:
        status = await asyncio.shield(run_in_threadpool(persist, result))
        if status == "discarded" and state is not None and graph.checkpointer:
            await graph.checkpointer.adelete_thread(thread)
        log_execution(*context, status)
