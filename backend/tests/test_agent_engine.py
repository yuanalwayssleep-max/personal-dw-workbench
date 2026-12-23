"""离线验证 Agent 工具调用及会话隔离。"""
from unittest import IsolatedAsyncioTestCase

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from app.agent_engine.engine import build_agent, invoke_agent


@tool
def project_name() -> str:
    """返回测试项目名称。"""
    return "示例项目"


class ToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


class AgentEngineTest(IsolatedAsyncioTestCase):
    async def test_tool_result_and_history_stay_in_their_thread(self):
        model = ToolModel(responses=[
            AIMessage(content="", tool_calls=[{"name": "project_name", "args": {}, "id": "lookup"}]),
            AIMessage(content="已查询"),
            AIMessage(content="另一任务"),
            AIMessage(content="已继续"),
        ])
        agent = build_agent(model=model, system_prompt="测试", tools=[project_name],
                            checkpointer=InMemorySaver())
        first = await invoke_agent(agent, "查询项目", thread_id="a", recursion_limit=8)
        self.assertEqual([m.content for m in first["messages"] if isinstance(m, ToolMessage)], ["示例项目"])
        other = await invoke_agent(agent, "新任务", thread_id="b")
        self.assertEqual([m.content for m in other["messages"]], ["新任务", "另一任务"])
        resumed = await invoke_agent(agent, "继续", thread_id="a")
        self.assertEqual([m.content for m in resumed["messages"] if isinstance(m, HumanMessage)],
                         ["查询项目", "继续"])

    def test_duplicate_tool_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "同名工具"):
            build_agent(model=ToolModel(responses=[]), system_prompt="测试", tools=[project_name, project_name])
