"""智能问数图在选中的节点完成后补充回复及其来源。"""

from typing import NotRequired

from app.agents.common import AgentInput


class ChatState(AgentInput):
    agent_name: NotRequired[str]
    answer: NotRequired[str]
