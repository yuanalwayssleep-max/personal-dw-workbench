"""业务方声明工具与输出格式，LangGraph 负责执行模型和工具循环。"""
from collections.abc import Sequence

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.constants import CONFIG_KEY_CHECKPOINTER
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Durability

from .context import checkpoint_thread, require_child, require_dispatch, trace_metadata


class GuardedGraph:
    """只开放经过调度的异步调用和只读快照。禁止绕过校验直接使用图的其他执行接口。"""

    def __init__(self, graph: CompiledStateGraph, *actions: str):
        self.__graph = graph
        self.__actions = actions

    @property
    def checkpointer(self):
        return self.__graph.checkpointer

    async def aget_state(self, config):
        return await self.__graph.aget_state(config)

    async def ainvoke(self, inputs, config=None, **kwargs):
        if self.__actions == ("conversation",):
            require_dispatch("conversation")
        else:
            require_child(*self.__actions)
        supplied = (config or {}).get("configurable", {}).get("thread_id")
        if supplied is not None and supplied != checkpoint_thread():
            raise RuntimeError("子图不能切换主 Agent 的线程")
        return await self.__graph.ainvoke(inputs, config=config, **kwargs)


def build_agent(*, model: BaseChatModel, system_prompt: str,
                checkpointer: BaseCheckpointSaver | None = None,
                tools: Sequence[BaseTool] = (), response_format=None) -> CompiledStateGraph:
    """工具按 Agent 显式注入，不从全局目录自动发现或授予权限。"""
    names = [tool.name for tool in tools]
    if len(names) != len(set(names)):
        raise ValueError('同一 Agent 不允许注册同名工具')
    return create_agent(model=model, system_prompt=system_prompt, tools=list(tools),
                        checkpointer=checkpointer, response_format=response_format)


def checkpoint_config(thread_id: str | None = None) -> dict:
    """显式禁用本次调用的 saver，避免已编译图或子图回退到启动时绑定的存储。"""
    thread = checkpoint_thread(thread_id)
    return {"thread_id": thread} if thread else {CONFIG_KEY_CHECKPOINTER: None}


async def invoke_agent(agent: CompiledStateGraph | GuardedGraph, content: str, *, thread_id: str | None = None,
                       recursion_limit: int | None = None, durability: Durability = "async") -> dict:
    """线程由调用方按业务会话或节点轮次分配。保留图的结构化结果和原始消息。"""
    if not content.strip():
        raise ValueError('Agent 输入不能为空')
    config = {'configurable': checkpoint_config(thread_id)}
    thread = config['configurable'].get('thread_id')
    if thread and thread.startswith(("requirement:", "workbench:")):
        config["metadata"] = {"retention": "document-v1", **trace_metadata()}
    if recursion_limit is not None:
        if recursion_limit < 1:
            raise ValueError('执行步数上限必须为正数')
        config['recursion_limit'] = recursion_limit
    return await agent.ainvoke({'messages': [{'role': 'user', 'content': content}]}, config=config,
                               durability=durability if thread else None)
