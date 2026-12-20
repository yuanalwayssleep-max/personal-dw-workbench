"""构建一次问数请求的 LangGraph 工作流，持久化由业务服务负责。"""

from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.common import AgentNode

from .registry import build_registry
from .router import select_agent
from .state import ChatState


def _as_graph_node(node: AgentNode):
    async def invoke(state: ChatState) -> dict[str, str]:
        answer = await node.reply(state)
        if not isinstance(answer, str) or not answer.strip() or "\x00" in answer:
            raise ValueError("Agent 未返回有效文本")
        return {"answer": answer, "agent_name": node.name}

    return invoke


def build_data_qa_graph(
    model: BaseChatModel,
    requirement_agent: CompiledStateGraph,
    *,
    extra_nodes: Sequence[AgentNode] = (),
) -> CompiledStateGraph:
    """每轮只执行首个匹配节点，保留稳定的节点名供回复记录使用。"""
    nodes = build_registry(model, requirement_agent, extra_nodes)
    graph = StateGraph(ChatState)
    for node in nodes:
        graph.add_node(node.name, _as_graph_node(node))
        graph.add_edge(node.name, END)

    def route(state: ChatState) -> str:
        return select_agent(state, nodes)

    graph.add_conditional_edges(START, route, [node.name for node in nodes])
    return graph.compile(checkpointer=False, name="data_qa")
