"""智能问数。短事务先保存问题，再由后台任务在事务外调用 LangGraph。"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.agents.data_qa import ChatState
from app.models.data_qa import QaConversation, QaMessage
from app.schemas.data_qa import Conversation, ConversationDetail, Message, MessageDetail, SendMessage, Turn

logger = logging.getLogger(__name__)
REPLY_TIMEOUT = 120
HISTORY_PAIRS = 20
HISTORY_CHARS = 32_000


def now() -> datetime:
    return datetime.now(timezone.utc)


def expired(message: QaMessage) -> bool:
    # 服务异常退出时可能来不及回写失败。额外留出落库时间，到期后允许用户原位重试。
    return message.status == "pending" and message.updated_at < now() - timedelta(seconds=REPLY_TIMEOUT + 10)


def message_view(message: QaMessage) -> Message:
    view = Message.model_validate(message)
    if expired(message):
        view.status = "failed"
    return view


class DataQaService:
    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id

    def conversations(self, keyword: str | None) -> list[Conversation]:
        query = select(QaConversation).where(QaConversation.user_id == self.user_id)
        term = (keyword or "").strip()
        if term:
            query = query.where(QaConversation.title.icontains(term, autoescape=True))
        query = query.order_by(QaConversation.updated_at.desc(), QaConversation.id.desc()).limit(50)
        return [Conversation.model_validate(row) for row in self.db.scalars(query)]

    def _conversation(self, cid: int, *, lock: bool = False) -> QaConversation:
        query = select(QaConversation).where(QaConversation.id == cid, QaConversation.user_id == self.user_id)
        row = self.db.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise HTTPException(404, "会话不存在")
        return row

    def _message(self, cid: int, mid: int) -> QaMessage:
        row = self.db.scalar(select(QaMessage).where(QaMessage.conversation_id == cid, QaMessage.id == mid))
        if row is None:
            raise HTTPException(404, "消息不存在")
        return row

    def detail(self, cid: int) -> ConversationDetail:
        conversation = self._conversation(cid)
        rows = self.db.scalars(select(QaMessage).where(QaMessage.conversation_id == cid)
                               .order_by(QaMessage.created_at, QaMessage.id))
        return ConversationDetail(conversation=conversation, messages=[message_view(row) for row in rows])

    def message(self, cid: int, mid: int) -> MessageDetail:
        conversation = self._conversation(cid)
        return MessageDetail(conversation=conversation, message=message_view(self._message(cid, mid)))

    def rename(self, cid: int, title: str) -> Conversation:
        conversation = self._conversation(cid, lock=True)
        conversation.title = title
        conversation.updated_at = now()
        result = Conversation.model_validate(conversation)
        self.db.commit()
        return result

    def delete(self, cid: int) -> None:
        self.db.delete(self._conversation(cid, lock=True))
        self.db.commit()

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
        if payload.conversation_id is None:
            text = payload.content
            title = text[:20] + ("…" if len(text) > 20 else "")
            conversation = QaConversation(user_id=self.user_id, title=title, created_at=now())
            self.db.add(conversation)
            self.db.flush()
        else:
            conversation = self._conversation(payload.conversation_id, lock=True)
            self._ensure_idle(conversation.id)
        stamp = now()
        question = QaMessage(conversation_id=conversation.id, role="user", content=payload.content,
                             status="completed", created_at=stamp, updated_at=stamp)
        self.db.add(question)
        self.db.flush()
        reply = QaMessage(conversation_id=conversation.id, role="assistant", reply_to_id=question.id,
                          status="pending", created_at=stamp, updated_at=stamp)
        self.db.add(reply)
        return self._commit_turn(conversation, question, reply)

    def retry(self, cid: int, mid: int) -> Turn:
        conversation = self._conversation(cid, lock=True)
        reply = self._message(cid, mid)
        if reply.role != "assistant" or (reply.status != "failed" and not expired(reply)):
            raise HTTPException(409, "只能重试失败的回复")
        self._ensure_idle(cid)
        question = self._message(cid, reply.reply_to_id)
        reply.status = "pending"
        reply.updated_at = now()
        return self._commit_turn(conversation, question, reply)

    def _commit_turn(self, conversation: QaConversation, question: QaMessage, reply: QaMessage) -> Turn:
        conversation.updated_at = reply.updated_at
        self.db.flush()
        turn = Turn(conversation=conversation, question=question, reply=reply)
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
                   question.role == "user", reply.status == "completed")
            .order_by(question.id.desc()).limit(HISTORY_PAIRS)
        )
        history = []
        remaining = HISTORY_CHARS
        for prompt, answer in rows:
            remaining -= len(prompt) + len(answer)
            if remaining < 0:
                break
            history.extend([{"role": "assistant", "content": answer}, {"role": "user", "content": prompt}])
        history.reverse()
        return history

    def graph_input(self, turn: Turn) -> ChatState:
        self._conversation(turn.conversation.id)
        return ChatState(conversation_id=turn.conversation.id, history=self._history(turn),
                         question=turn.question.content)

    def finish(self, turn: Turn, result: ChatState | None) -> None:
        # 与发送、重试、删除按同一顺序加锁。已删除或已开始新一轮重试时丢弃迟到的结果。
        conversation = self.db.scalar(select(QaConversation).where(
            QaConversation.id == turn.conversation.id, QaConversation.user_id == self.user_id,
        ).with_for_update())
        if conversation is None:
            return
        reply = self._message(conversation.id, turn.reply.id)
        if reply.status != "pending" or reply.updated_at != turn.reply.updated_at:
            return
        if result is not None and not expired(reply):
            reply.content = result["answer"]
            reply.agent_name = result["agent_name"]
            reply.status = "completed"
        else:
            reply.status = "failed"
        conversation.updated_at = reply.updated_at = now()
        self.db.commit()


async def generate_reply(sessions: sessionmaker, graph, user_id: str, turn: Turn) -> None:
    """后台任务使用独立短会话。日志只写消息编号和错误类别，不记录用户输入或模型凭据。"""
    def load():
        with sessions() as db:
            return DataQaService(db, user_id).graph_input(turn)

    def persist(result):
        with sessions() as db:
            DataQaService(db, user_id).finish(turn, result)

    result = None
    try:
        state = await run_in_threadpool(load)
        result = await asyncio.wait_for(graph.ainvoke(state), timeout=REPLY_TIMEOUT)
    except Exception as exc:
        logger.warning("问数回复 %s 失败，错误类型 %s", turn.reply.id, type(exc).__name__)
    finally:
        await run_in_threadpool(persist, result)
