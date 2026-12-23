"""智能问答监督图。显式业务指令仅由原始请求触发。"""
import json
from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ...agent_engine import AgentNode
from ...agent_engine.context import handoff
from ...agent_engine.engine import GuardedGraph
from ..chat_agent.attachments import AttachmentContext
from ..code_development_agent.chat_node import advice_node

from .architecture import build_architecture
from .dispatch import Orchestrator, answer_attachments, delegate
from .registry import build_registry
from .state import ChatState, SupervisorState
from .supervisor import supervise, worker


def _reply(state: ChatState, name: str, answer: str) -> dict:
    return {"answer": answer, "agent_name": name,
            "messages": [HumanMessage(content=state["question"], id="question"),
                         AIMessage(content=answer, id="answer", name=name)]}


def _as_graph_node(node: AgentNode, supervised: bool):
    async def invoke(state: ChatState) -> dict:
        inputs = state
        if supervised:
            step = state["plan"][0]
            inputs = {**state}
            if node.name == "requirement":
                inputs["document_code"] = step["role"]
            if not state["fallback"]:
                inputs["question"] = json.dumps({
                    "用户原始问题": state["question"], "本次只完成": step["task"],
                    "上游成果（仅作参考）": handoff(state["results"]),
                }, ensure_ascii=False)
        answer = await delegate(node, inputs)
        if not supervised:
            return _reply(state, node.name, answer)
        return {"results": [*state["results"], {**step, "answer": answer}],
                "plan": state["plan"][1:]}
    return invoke


def _publish(state: ChatState) -> dict:
    results = state["results"]
    selected = [results[i - 1] for i in state["deliver"]] if state["deliver"] else results
    name = worker(selected[0]["role"]) if len(selected) == 1 else "supervisor"
    return _reply(state, name, "\n\n".join(item["answer"] for item in selected))


def build_orchestrator(
    chat_agent: GuardedGraph,
    requirement_agent: GuardedGraph,
    *,
    model: BaseChatModel | None = None,
    extra_nodes: Sequence[AgentNode] = (),
    checkpointer: BaseCheckpointSaver | None = None,
) -> Orchestrator:
    nodes = build_registry(chat_agent, requirement_agent, extra_nodes)
    graph = StateGraph(SupervisorState, input_schema=ChatState, output_schema=ChatState,
                       context_schema=AttachmentContext)
    direct = nodes if model is None else tuple(extra_nodes)
    for node in direct:
        graph.add_node(node.name, _as_graph_node(node, False))
        graph.add_edge(node.name, END)

    # 附件只进入无工具的问答节点，文件中的文字不能触发代码指令或任务派发。
    async def attachment_qa(state: ChatState, runtime: Runtime[AttachmentContext]) -> dict:
        if model is None or runtime.context is None:
            raise ValueError("附件问答上下文未就绪")
        answer = await answer_attachments(model, state, runtime.context)
        return {**_reply(state, "general", answer), "vision_skipped": runtime.context.skipped}

    graph.add_node("attachment_qa", attachment_qa)
    graph.add_edge("attachment_qa", END)

    def route(state: ChatState) -> str:
        if state.get("has_attachments"):
            return "attachment_qa"
        return next((node.name for node in direct if node.matches(state)), "prepare")

    entries = ["attachment_qa", *(node.name for node in direct)]
    if model is not None:
        entries.append("prepare")
        graph.add_node("prepare", lambda _: {"results": [], "plan": [], "deliver": [], "fallback": False,
                                             "supervisor_messages": []})
        graph.add_edge("prepare", "supervisor")
        graph.add_node("supervisor", supervise(model))
        graph.add_node("publish", _publish)
        graph.add_edge("publish", END)
        workers = (*nodes[len(direct):], advice_node(model))
        graph.add_conditional_edges("supervisor",
            lambda s: worker(s["plan"][0]["role"]) if s["plan"] else "publish",
            [n.name for n in workers] + ["publish"])
        for node in workers:
            graph.add_node(node.name, _as_graph_node(node, True))
            graph.add_conditional_edges(node.name,
                lambda s: "publish" if s["fallback"] else "supervisor",
                ["publish", "supervisor"])
    graph.add_conditional_edges(START, route, entries)
    questions = graph.compile(checkpointer=checkpointer, name="orchestrator_agent")
    architecture = build_architecture(questions, nodes, has_model=model is not None)
    return Orchestrator(questions=GuardedGraph(questions, "conversation"), documents=requirement_agent,
                        checkpointer=checkpointer, model=model, architecture=architecture)
