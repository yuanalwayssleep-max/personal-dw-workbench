"""在建图时确定本应用的节点及优先级，各应用实例不共享可变注册表。"""

from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START
from langgraph.graph.state import CompiledStateGraph

from app.agents.common import AgentNode

from .agent import general_node, requirement_node
from .state import ChatState


def build_registry(
    model: BaseChatModel,
    requirement_agent: CompiledStateGraph,
    extra_nodes: Sequence[AgentNode] = (),
) -> tuple[AgentNode, ...]:
    """扩展节点优先，其次是需求分析，最后由通用问答接管。"""
    nodes = (*extra_nodes, requirement_node(requirement_agent), general_node(model))
    names: set[str] = set()
    for node in nodes:
        if not node.name.isidentifier() or len(node.name) > 64:
            raise ValueError("Agent 名称应为不超过 64 个字符的标识符")
        if node.name in (START, END) or node.name in ChatState.__annotations__:
            raise ValueError(f"Agent 名称与图保留名称冲突：{node.name}")
        if node.name in names:
            raise ValueError(f"Agent 名称重复：{node.name}")
        names.add(node.name)
    return nodes
