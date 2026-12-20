"""可注册的对话节点只接收本轮输入，返回纯文本，不负责会话持久化。"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypedDict


class AgentInput(TypedDict):
    """history 按时间正序，仅包含当前问题之前已完成的问答。"""

    conversation_id: int
    history: list[dict[str, str]]
    question: str


@dataclass(frozen=True)
class AgentNode:
    """name 写入回复记录。matches 只判断是否接管本轮，reply 异步生成非空文本。"""

    name: str
    matches: Callable[[AgentInput], bool]
    reply: Callable[[AgentInput], Awaitable[str]]
