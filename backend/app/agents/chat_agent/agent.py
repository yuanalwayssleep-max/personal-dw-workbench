"""使用业务会话提供的历史生成回复，检查点按本次回复独立保存。"""

from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.base import BaseCheckpointSaver, empty_checkpoint
from langgraph.config import get_config
from langgraph.constants import CONFIG_KEY_CHECKPOINTER

from ...agent_engine import AgentInput, AgentNode
from ...agent_engine.engine import GuardedGraph, build_agent
from ...agent_engine.context import trace_metadata

SYSTEM_PROMPT = Path(__file__).with_name("sys_prompt.md").read_text(encoding="utf-8").strip()


def create_chat_agent(model: BaseChatModel, *, checkpointer: BaseCheckpointSaver | None = None) -> GuardedGraph:
    graph = build_agent(model=model, system_prompt=SYSTEM_PROMPT, checkpointer=checkpointer)
    return GuardedGraph(graph, "conversation:general")


def chat_node(agent: GuardedGraph) -> AgentNode:
    async def reply(state: AgentInput) -> str:
        messages = [*state["history"], {"role": "user", "content": state["question"]}]
        conf = get_config()["configurable"]
        result = await agent.ainvoke({"messages": messages}, durability="exit" if conf.get("thread_id") else None)
        replies = result.get("messages", [])
        if not replies or not isinstance(replies[-1], AIMessage):
            raise ValueError("通用问答 Agent 未返回助手消息")
        # LangGraph 1.3 的临时子图正常退出时跳过 exit 写入，显式保留本次调用的最终消息。
        saver = conf.get(CONFIG_KEY_CHECKPOINTER, agent.checkpointer)
        if saver:
            namespace = conf.get("checkpoint_ns", "")
            if conf.get("thread_id") and ":" in namespace:
                checkpoint = empty_checkpoint()
                checkpoint["channel_values"] = {"messages": replies}
                checkpoint["channel_versions"] = {"messages": checkpoint["id"]}
                checkpoint["updated_channels"] = ["messages"]
                await saver.aput(
                    {"configurable": {"thread_id": conf["thread_id"], "checkpoint_ns": namespace}},
                    checkpoint, {"source": "loop", "step": 1, "agent": "general", **trace_metadata()},
                    checkpoint["channel_versions"])
        return replies[-1].text

    # general 已写入历史消息，沿用原有来源标识。
    return AgentNode("general", lambda _: True, reply)
