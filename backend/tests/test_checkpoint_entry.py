import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.agents.orchestrator_agent.controlled import CodeRuntime, CodingTask, DesignTask
from app.agent_engine.context import checkpoint_thread, supervision
from app.agent_engine.telemetry import bind_recorder, source
from app.agents.chat_agent import create_chat_agent
from app.agents.orchestrator_agent import build_orchestrator
from app.agents.orchestrator_agent.dispatch import conversation
from app.agents.requirement_analysis_agent import CHECKPOINT_TYPES, create_requirement_agent
from tests.test_requirement_generation import DocumentModel
from tests.test_controlled_dispatch import design_model
from app.agents.orchestrator_agent import Orchestrator


class CheckpointEntryTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.saver = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))
        self.chat = create_chat_agent(FakeListChatModel(responses=["回复"]), checkpointer=self.saver)
        self.docs = create_requirement_agent(model=DocumentModel(), checkpointer=self.saver)
        self.graph = build_orchestrator(self.chat, self.docs, checkpointer=self.saver)
        self.state = {"conversation_id": 1, "user_id": "17", "question": "你好", "history": []}

    async def test_no_thread_disables_parent_and_both_subgraphs_but_preserves_usage(self):
        events = []
        with bind_recorder("17", events.append), source("data_qa", "1"):
            reply = await conversation(self.graph, self.state)
            doc = await conversation(self.graph, dict(self.state, question="生成产品设计"))
        self.assertEqual(reply["answer"], "回复")
        self.assertEqual(doc["agent_name"], "requirement")
        self.assertEqual([e["agent_code"] for e in events if e["status"] == "running"],
                         ["orchestrator_agent", "chat_agent", "orchestrator_agent", "requirement_analysis_agent"])
        self.assertEqual(list(self.saver.list(None)), [])
        self.assertFalse(self.saver.writes)
        self.assertFalse(self.saver.blobs)

    async def test_shared_graph_concurrent_calls_do_not_leak_policy(self):
        await asyncio.gather(conversation(self.graph, self.state, "data-qa:kept"),
                             conversation(self.graph, dict(self.state, question="私有临时输入")))
        rows = list(self.saver.list(None))
        self.assertEqual({r.config["configurable"]["thread_id"] for r in rows}, {"data-qa:kept"})
        self.assertTrue(any(r.config["configurable"]["checkpoint_ns"].startswith("general:") for r in rows))
        self.assertNotIn("私有临时输入", str(rows))
        self.assertIs(self.graph.checkpointer, self.saver)
        self.assertIs(self.chat.checkpointer, self.saver)

    async def test_parent_controls_document_including_disabled_and_override(self):
        agent = Orchestrator(documents=self.docs, model=design_model(), checkpointer=self.saver)
        async def run(thread_id=None):
            return await agent.run(DesignTask("requirement", "product_design",
                                                    '{"node_code":"product_design"}', thread_id))

        self.assertTrue(await run())
        with supervision():
            self.assertTrue(await run("child-cannot-enable"))
        self.assertEqual(list(self.saver.list(None)), [])
        with supervision("requirement:kept"):
            self.assertTrue(await run("child-cannot-override"))
        self.assertEqual({c.config["configurable"]["thread_id"] for c in self.saver.list(None)}, {"requirement:kept"})
        self.assertIsNone(checkpoint_thread())

    async def test_background_code_inherits_without_overwriting_parent(self):
        async def run():
            model = SimpleNamespace(limit=1, next=AsyncMock(return_value='{"action":"finish","summary":"完成"}'))
            with patch("app.agents.orchestrator_agent.dispatch.CodeModel", return_value=model):
                return await self.graph.run(CodingTask("agent_task", "任务", "code:task:demo:1"),
                                            runtime=CodeRuntime(None, object(), str, AsyncMock()))

        with supervision():
            background = asyncio.create_task(run())
        self.assertEqual(await background, ("完成", False))
        self.assertEqual(list(self.saver.list(None)), [])
        await conversation(self.graph, self.state, "data-qa:parent")
        with supervision("data-qa:parent"):
            background = asyncio.create_task(run())
        await background
        rows = list(self.saver.list(None))
        self.assertEqual({r.config["configurable"]["thread_id"] for r in rows}, {"data-qa:parent"})
        self.assertTrue(any(r.config["configurable"]["checkpoint_ns"] == "code:task:demo:1" for r in rows))
        root = await self.graph.questions.aget_state({"configurable": {"thread_id": "data-qa:parent"}})
        self.assertEqual(root.values["answer"], "回复")
