"""业务 Agent 共用的模型工厂和调用约定。"""

from .llm.model_factory import create_chat_model
from .contracts import AgentInput, AgentNode

__all__ = ["AgentInput", "AgentNode", "create_chat_model"]
