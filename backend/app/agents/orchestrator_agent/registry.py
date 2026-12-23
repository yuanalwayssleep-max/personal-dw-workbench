"""在建图时确定本应用的节点及优先级，各应用实例不共享可变注册表。"""

from collections.abc import Sequence

from langgraph.graph import END, START

from ...agent_engine import AgentNode
from ...agent_engine.engine import GuardedGraph
from ..chat_agent import chat_node
from ..requirement_analysis_agent.chat_node import requirement_node

from .state import SupervisorState

# 同一 Agent 可以承担多个问答节点，受控任务也复用其执行编码。
CHAT_AGENT = "chat_agent"
DESIGN_AGENT = "requirement_analysis_agent"
CODING_AGENT = "code_development_agent"
RELEASE_AGENT = "release_agent"
CHAT_ROLES = {"general": CHAT_AGENT, "requirement": DESIGN_AGENT, "code_advice": CODING_AGENT}


def build_registry(
    chat_agent: GuardedGraph,
    requirement_agent: GuardedGraph,
    extra_nodes: Sequence[AgentNode] = (),
) -> tuple[AgentNode, ...]:
    """扩展节点优先，其次是需求分析，最后由通用问答接管。"""
    nodes = (*extra_nodes, requirement_node(requirement_agent), chat_node(chat_agent))
    reserved = {START, END, RELEASE_AGENT, "orchestrator_agent", "supervisor", "prepare", "publish",
                "code_advice", "attachment", "attachment_qa", *SupervisorState.__annotations__}
    names: set[str] = set()
    for node in nodes:
        if not node.name.isidentifier() or len(node.name) > 64:
            raise ValueError("Agent 名称应为不超过 64 个字符的标识符")
        if node.name in reserved:
            raise ValueError(f"Agent 名称与图保留名称冲突：{node.name}")
        if node.name in names:
            raise ValueError(f"Agent 名称重复：{node.name}")
        names.add(node.name)
    return nodes
