"""自研模型循环按新增消息写入 LangGraph 检查点，避免每一步重复保存整个仓库上下文。"""
from uuid import uuid4
from .context import checkpoint_thread, trace_metadata

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.base import BaseCheckpointSaver, empty_checkpoint


class MessageJournal:
    def __init__(self, saver: BaseCheckpointSaver, thread_id: str, *, namespace: str = ""):
        self.saver = saver
        self.thread_id = thread_id
        self.config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": namespace}}
        self.step = 0

    @classmethod
    def for_entry(cls, saver: BaseCheckpointSaver | None, entry_id: str) -> "MessageJournal | None":
        thread = checkpoint_thread(entry_id)
        if saver is None or thread is None:
            return None
        # 独立任务沿用原线程。问答派生任务写入子命名空间，不能覆盖父图最终答案。
        return cls(saver, thread, namespace=entry_id if thread != entry_id else "")

    async def append(self, *messages: BaseMessage, finished: bool = False) -> None:
        checkpoint = empty_checkpoint()
        for message in messages:
            message.id = uuid4().hex
        checkpoint["channel_values"] = {"messages": list(messages)}
        checkpoint["channel_versions"] = {"messages": checkpoint["id"]}
        checkpoint["updated_channels"] = ["messages"]
        self.config = await self.saver.aput(
            self.config, checkpoint,
            {"source": "input" if self.step == 0 else "loop", "step": self.step,
             "agent": "code_development_agent", "retention": "code-v1", "finished": finished, **trace_metadata()},
            checkpoint["channel_versions"],
        )
        self.step += 1
