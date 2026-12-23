"""隔离 PostgreSQL schema 验证清理范围和压缩后的读取。"""
from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

from app.agent_engine.checkpoints import MessageJournal
from app.agents.chat_agent import create_chat_agent
from app.agents.orchestrator_agent import build_orchestrator, Orchestrator
from tests.test_controlled_dispatch import design_model
from app.agents.orchestrator_agent.dispatch import conversation, DesignTask
from app.agents.requirement_analysis_agent import CHECKPOINT_TYPES, create_requirement_agent
from app.core.config import settings
from app.workers.checkpoint_retention import compact
from tests.test_requirement_generation import DocumentModel


class RetentionTest(IsolatedAsyncioTestCase):
    async def test_completed_only_and_resume(self):
        async with await AsyncConnection.connect(settings.psycopg_database_url.get_secret_value(),
                                                 autocommit=True, row_factory=dict_row) as conn:
            schema = sql.Identifier("retention_" + uuid4().hex)
            await conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            try:
                await conn.execute(sql.SQL("SET search_path TO {}").format(schema))
                await self.check_policy(conn)
            finally:
                await conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

    async def check_policy(self, conn):
        saver = AsyncPostgresSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))
        await saver.setup()
        docs = create_requirement_agent(model=DocumentModel(), checkpointer=saver)
        graph = build_orchestrator(create_chat_agent(FakeListChatModel(responses=["回复"]), checkpointer=saver),
                                   docs, model=FakeListChatModel(responses=[
                                       '{"plan":[{"role":"general","task":"回答"}]}', '{"deliver":[1]}']),
                                   checkpointer=saver)
        qa = {"configurable": {"thread_id": "data-qa:example"}, "metadata": {"retention": "qa-v1"}}
        state = {"conversation_id": 1, "history": [], "question": "你好"}
        self.assertEqual((await conversation(graph, state))["answer"], "回复")
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            cursor = await conn.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table)))
            self.assertEqual((await cursor.fetchone())["n"], 0, table)
        await conversation(graph, state, "data-qa:example")
        self.assertEqual(len([row async for row in saver.alist(qa)]), 8)
        doc = {"configurable": {"thread_id": "requirement:1", "checkpoint_ns": ""}}
        designs = Orchestrator(documents=docs, model=design_model(), checkpointer=saver)

        async def generate():
            await designs.run(DesignTask("requirement", "product_design", '{"node_code":"product_design"}', "requirement:1"))
        await generate()
        await generate()
        self.assertEqual(len([row async for row in saver.alist(doc)]), 2)
        for name in ("complete", "running", "legacy"):
            journal = MessageJournal(saver, "code:task:" + name)
            await journal.append(HumanMessage(content="需求"))
            await journal.append(AIMessage(content="完成"), finished=name != "running")
        await conn.execute("UPDATE checkpoints SET metadata = metadata - 'retention' WHERE thread_id='code:task:legacy'")
        self.assertEqual(await compact(saver), 0)

        async def age(days):
            await conn.execute("""UPDATE checkpoints SET checkpoint = jsonb_set(checkpoint, '{ts}',
                to_jsonb(now() - make_interval(days => %s)))""", (days,))
        for days in (8, 31, 91):
            await age(days)
            self.assertEqual(await compact(saver), 1, days)
        self.assertEqual(await compact(saver), 0)
        state = (await graph.questions.aget_state(qa)).values
        self.assertEqual(state["answer"], "回复")
        first, last = state["supervisor_messages"]
        self.assertEqual([m.type for m in first["messages"]], ["system", "human", "ai"])
        self.assertIn("你好", first["messages"][1].content)
        self.assertEqual(last["messages"][-1].content, '{"deliver":[1]}')
        self.assertEqual(len([row async for row in saver.alist(doc)]), 1)
        await generate()
        self.assertEqual(len((await docs.aget_state(doc)).values["messages"]), 9)
        for name, count in (("running", 2), ("legacy", 2), ("complete", 1)):
            rows = [row async for row in saver.alist({"configurable": {"thread_id": "code:task:" + name}})]
            self.assertEqual(len(rows), count)
            self.assertEqual(rows[0].checkpoint["channel_values"]["messages"][0].content, "完成")
