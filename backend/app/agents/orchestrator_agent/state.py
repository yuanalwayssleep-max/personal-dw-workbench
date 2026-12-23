"""主 Agent在选中的节点完成后补充回复及其来源。"""

from typing import Literal, NotRequired, TypedDict

from langchain_core.messages import BaseMessage

from ...agent_engine import AgentInput


class ChatState(AgentInput):
    has_attachments: NotRequired[bool]
    vision_skipped: NotRequired[bool]
    agent_name: NotRequired[str]
    answer: NotRequired[str]
    messages: NotRequired[list[BaseMessage]]
    plan: NotRequired[list[dict[str, str]]]
    results: NotRequired[list[dict[str, str]]]
    deliver: NotRequired[list[int]]
    fallback: NotRequired[bool]


class SupervisorExchange(TypedDict):
    run_id: str | None
    request_id: str | None
    request_ids: list[str]
    status: Literal["accepted", "invalid_decision", "timeout", "model_error"]
    messages: list[BaseMessage]


class SupervisorState(ChatState):
    """规划记录只在根图内部持久化，问答输入、子节点和最终输出沿用 ChatState。"""
    supervisor_messages: NotRequired[list[SupervisorExchange]]
