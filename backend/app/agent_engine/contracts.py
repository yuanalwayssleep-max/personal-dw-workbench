"""可注册的对话节点只接收本轮输入，返回纯文本，不负责会话持久化。"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, NotRequired, TypedDict

from .context import require_child, require_dispatch


class AgentInput(TypedDict):
    """history 按时间正序，仅包含当前问题之前已完成的问答。"""

    conversation_id: int
    history: list[dict[str, str]]
    question: str
    user_id: NotRequired[str]
    document_code: NotRequired[str]


@dataclass(frozen=True)
class AgentNode:
    """name 写入回复记录。matches 只判断是否接管本轮，reply 异步生成非空文本。"""

    name: str
    matches: Callable[[AgentInput], bool]
    reply: Callable[[AgentInput], Awaitable[str]]
    # 仅用于架构图的公开说明，不参与节点匹配、调度或工具授权。
    display_name: str = ""
    description: str = ""
    tools: tuple[str, ...] = ()

    def __post_init__(self):
        handler = self.reply
        name = self.name

        async def guarded(inputs: AgentInput) -> str:
            if name == "code_agent":
                # 显式命令由主图提交，后台编码另经 Orchestrator.run 派发。
                require_dispatch("conversation")
            else:
                require_child(f"conversation:{name}")
            return await handler(inputs)

        object.__setattr__(self, "reply", guarded)


@dataclass(frozen=True, slots=True)
class ArchitectureNode:
    id: str
    name: str
    type: Literal["master", "agent", "capability"]
    description: str
    scenarios: tuple[str, ...]
    tools: tuple[str, ...] = ()
    routes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ArchitectureEdge:
    source: str
    target: str
    label: str


@dataclass(frozen=True, slots=True)
class Architecture:
    """单个服务实例的只读快照，执行对象和对话内容不进入此契约。"""
    generated_at: datetime
    nodes: tuple[ArchitectureNode, ...]
    edges: tuple[ArchitectureEdge, ...]
