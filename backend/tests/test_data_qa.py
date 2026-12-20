"""真实 ASGI、LangGraph 与 PostgreSQL 集成测试，身份和模型均为本地测试替身。"""
import asyncio
import json
from datetime import timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.agents.data_qa import AgentNode, build_data_qa_graph
from app.agents.require_agent import create_requirement_agent
from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.models.data_qa import QaConversation, QaMessage
from app.schemas.data_qa import SendMessage
from app.services.data_qa_service import DataQaService, now
from tests.test_requirement_generation import DocumentModel


class AgentRegistrationTest(IsolatedAsyncioTestCase):
    """直接在内存中编译图，验证扩展入口，无需创建问数会话。"""

    def setUp(self):
        self.model = FakeListChatModel(responses=["通用问答"])
        self.agent = create_requirement_agent(model=DocumentModel(), checkpointer=InMemorySaver())

    async def test_first_matching_extension_wins_and_registries_are_independent(self):
        first = AsyncMock(return_value="优先匹配")
        second = AsyncMock(return_value="备用回复")
        nodes = [AgentNode("metric", lambda _: True, first), AgentNode("model", lambda _: True, second)]
        graph = build_data_qa_graph(self.model, self.agent, extra_nodes=nodes)
        original = build_data_qa_graph(self.model, self.agent)
        state = {"conversation_id": 1, "history": [], "question": "生成产品设计"}
        result = await graph.ainvoke(state)
        self.assertEqual((result["agent_name"], result["answer"]), ("metric", "优先匹配"))
        first.assert_awaited_once()
        second.assert_not_awaited()
        self.assertEqual((await original.ainvoke(state))["agent_name"], "requirement")

    def test_invalid_names_fail_when_compiling(self):
        for name in ("general", "requirement", "question", "__start__", "__end__", "bad name", "x" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                node = AgentNode(name, lambda _: True, AsyncMock())
                build_data_qa_graph(self.model, self.agent, extra_nodes=[node])


class DataQaTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = "test_qa_" + uuid4().hex
        with engine.begin() as connection:
            connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        self.addCleanup(self.drop_schema, schema)
        isolated = create_engine(settings.database_url, connect_args={"options": f"-csearch_path={schema}"})
        self.addCleanup(isolated.dispose)
        Base.metadata.create_all(isolated, tables=[QaConversation.__table__, QaMessage.__table__])
        self.sessions = sessionmaker(isolated, autoflush=False)
        self.app = create_app()
        from app.routers.auth import require_user
        # 本模块隔离问数业务；真实令牌鉴权由 test_auth 覆盖。
        self.app.dependency_overrides[require_user] = lambda: None
        self.identity = 17

        @self.app.middleware("http")
        async def test_login(request, call_next):
            request.state.user_id = self.identity
            return await call_next(request)

        def database():
            with self.sessions() as db:
                yield db

        self.app.dependency_overrides[get_db] = database
        self.documents = DocumentModel()
        self.saver = InMemorySaver()
        self.agent = create_requirement_agent(model=self.documents, checkpointer=self.saver)
        self.seen = []

        async def specialist(state):
            self.seen.append(state)
            return "核对完成"

        self.set_graph(specialist)
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test/api/v1/data-qa/")
        self.addAsyncCleanup(self.client.aclose)

    def drop_schema(self, schema):
        with engine.begin() as connection:
            connection.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")

    def set_graph(self, specialist):
        self.app.state.data_qa_graph = build_data_qa_graph(
            FakeListChatModel(responses=["普通回复"]), self.agent,
            extra_nodes=[AgentNode("metric", lambda s: s["question"].startswith("指标"), specialist)],
        )

    async def send(self, content, cid=None):
        response = await self.client.post("messages", json={"conversation_id": cid, "content": content})
        self.assertEqual(response.status_code, 202, response.text)
        turn = response.json()["data"]
        self.assertEqual(turn["reply"]["status"], "pending")
        self.assertEqual(turn["reply"]["reply_to_id"], turn["question"]["id"])
        return turn

    async def read(self, path, **kwargs):
        response = await self.client.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["data"]

    async def test_end_to_end_history_and_extension(self):
        self.assertEqual(await self.read("conversations"), {"items": []})
        first = await self.send("   " + "订单统计" * 6 + "  ")
        cid = first["conversation"]["id"]
        self.assertEqual(first["conversation"]["title"], "订单统计" * 5 + "…")
        self.assertNotIn("user_id", first["conversation"])
        path = f"conversations/{cid}"
        poll = await self.read(f"{path}/messages/{first['reply']['id']}")
        self.assertEqual(poll["message"]["content"], "普通回复")
        await self.send("指标的口径", cid)
        self.assertEqual(self.seen[0]["history"], [
            {"role": "user", "content": "订单统计" * 6}, {"role": "assistant", "content": "普通回复"},
        ])
        await self.send("指标的新会话")
        self.assertEqual(self.seen[-1]["history"], [])
        self.assertEqual((await self.read("conversations"))["items"][1]["id"], cid)
        await self.send("指标复核", cid)
        self.assertEqual((await self.read("conversations"))["items"][0]["id"], cid)
        rows = (await self.read(path))["messages"]
        self.assertEqual([m["role"] for m in rows], ["user", "assistant"] * 3)
        self.assertEqual(rows[-1]["agent_name"], "metric")
        self.assertEqual((await self.client.delete(path)).json()["data"]["id"], cid)
        self.assertEqual((await self.client.get(path)).status_code, 404)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(QaMessage).where(QaMessage.conversation_id == cid)), 0)

    async def test_requirements_are_a_child_without_persistent_workflow_writes(self):
        first = await self.send("分析需求，编写订单产品设计")
        cid = first["conversation"]["id"]
        await self.send("补充日期范围", cid)
        await self.send("生成技术方案", cid)
        await self.send("生成验收标准", cid)
        docs = [json.loads(text) for text in self.documents.seen]
        self.assertEqual([doc["node_code"] for doc in docs],
                         ["product_design", "product_design", "technical_solution", "acceptance_criteria"])
        self.assertEqual(docs[1]["history"][0]["content"], first["question"]["content"])
        replies = (await self.read(f"conversations/{cid}"))["messages"][1::2]
        self.assertTrue(all(m["status"] == "completed" and m["agent_name"] == "requirement" for m in replies))
        self.assertIn("验收条目", replies[-1]["content"])
        self.assertEqual(list(self.saver.list(None)), [])
        self.assertIs(self.agent.checkpointer, self.saver)

    async def test_validation_and_authentication(self):
        self.identity = None
        response = await self.client.get("conversations?user_id=17", headers={"X-User-ID": "17"})
        self.assertEqual(response.status_code, 401)
        self.identity = 17
        for body in ({"content": " "}, {"content": "问" * 1001}, {"content": "x", "user_id": 18}):
            self.assertEqual((await self.client.post("messages", json=body)).status_code, 422)
        self.assertEqual((await self.read("conversations"))["items"], [])
        turn = await self.send(" 问" + "句" * 999 + " ")
        path = f"conversations/{turn['conversation']['id']}"
        for title in ("  ", "a" * 51):
            response = await self.client.put(path + "/title", json={"title": title})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["detail"][0]["msg"], "请输入会话名称，最多 50 字")
        rename = await self.client.put(path + "/title", json={"title": "  " + "名" * 50 + " "})
        self.assertEqual(rename.json()["data"]["title"], "名" * 50)
        self.assertEqual((await self.read(path))["conversation"]["title"], "名" * 50)
        self.app.state.data_qa_graph = None
        self.assertEqual((await self.client.post("messages", json={"content": "问"})).status_code, 503)
        self.assertEqual(len((await self.read("conversations"))["items"]), 1)

    async def test_every_read_and_write_is_scoped_to_owner(self):
        turn = await self.send("我的问题")
        cid = turn["conversation"]["id"]
        path = f"conversations/{cid}"
        message = f"{path}/messages/{turn['reply']['id']}"
        self.identity = "other"
        self.assertEqual(await self.read("conversations"), {"items": []})
        for response in (
            await self.client.get(path), await self.client.get(message),
            await self.client.put(path + "/title", json={"title": "更名"}),
            await self.client.post("messages", json={"content": "追加", "conversation_id": cid}),
            await self.client.post(message + "/retry"), await self.client.delete(path),
        ):
            self.assertEqual(response.status_code, 404)
        self.identity = 17
        self.assertEqual(len((await self.read(path))["messages"]), 2)

    async def test_search_filters_before_50_limit_and_escapes_wildcards(self):
        stamp = now()
        with self.sessions.begin() as db:
            db.add_all(QaConversation(user_id="17", title=title, updated_at=stamp)
                       for title in ["AbC%_订单", "abcxy订单", *[f"日汇总{i}" for i in range(51)]])
        recent = (await self.read("conversations"))["items"]
        self.assertEqual(len(recent), 50)
        self.assertEqual(recent[0]["title"], "日汇总50")
        results = (await self.read("conversations", params={"keyword": "  abc%_  "}))["items"]
        self.assertEqual([item["title"] for item in results], ["AbC%_订单"])

    async def test_failure_then_retry_uses_original_question_and_history(self):
        async def fail(state):
            self.seen.append(state)
            if len(self.seen) == 1:
                raise RuntimeError("模型错误不得返回客户端")
            return "恢复成功"

        self.set_graph(fail)
        cid = (await self.send("第一问"))["conversation"]["id"]
        turn = await self.send("指标问题", cid)
        mid = turn["reply"]["id"]
        path = f"conversations/{cid}/messages/{mid}"
        failed = (await self.read(path))["message"]
        self.assertEqual((failed["status"], failed["content"]), ("failed", None))
        await self.send("后来的提问", cid)
        response = await self.client.post(path + "/retry")
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["data"]["reply"]["id"], mid)
        self.assertEqual(self.seen[0]["history"], self.seen[1]["history"])
        self.assertEqual(self.seen[1]["question"], "指标问题")
        rows = (await self.read(f"conversations/{cid}"))["messages"]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[3]["content"], "恢复成功")
        self.assertEqual((await self.client.post(path + "/retry")).status_code, 409)
        self.assertEqual((await self.client.post(f"conversations/{cid}/messages/{turn['question']['id']}/retry")).status_code, 409)

    async def test_pending_blocks_duplicate_and_deletion_wins_over_late_reply(self):
        started, finish = asyncio.Event(), asyncio.Event()

        async def slow(state):
            started.set()
            await finish.wait()
            return "迟到的回复"

        self.set_graph(slow)
        request = asyncio.create_task(self.send("指标问题"))
        try:
            await asyncio.wait_for(started.wait(), 3)
            cid = (await self.read("conversations"))["items"][0]["id"]
            path = f"conversations/{cid}"
            rows = (await self.read(path))["messages"]
            self.assertEqual(rows[1]["status"], "pending")
            response = await self.client.post("messages", json={"conversation_id": cid, "content": "再次提问"})
            self.assertEqual(response.status_code, 409)
            self.assertEqual((await self.client.delete(path)).status_code, 200)
        finally:
            finish.set()
            await request
        self.assertEqual((await self.read("conversations"))["items"], [])

    async def test_timeout_and_recovery_after_interruption(self):
        async def blocked(state):
            await asyncio.Event().wait()

        self.set_graph(blocked)
        with patch("app.services.data_qa_service.REPLY_TIMEOUT", 0.02):
            turn = await self.send("指标超时")
        cid = turn["conversation"]["id"]
        self.assertEqual((await self.read(f"conversations/{cid}"))["messages"][1]["status"], "failed")
        with self.sessions() as db:
            attempt = DataQaService(db, "17").send(SendMessage(content="服务中断", conversation_id=cid))
            db.get(QaMessage, attempt.reply.id).updated_at = now() - timedelta(minutes=5)
            db.commit()
        path = f"conversations/{cid}/messages/{attempt.reply.id}"
        self.assertEqual((await self.read(path))["message"]["status"], "failed")
        self.assertEqual((await self.client.post(path + "/retry")).status_code, 202)
        self.assertEqual((await self.read(path))["message"]["status"], "completed")

    async def test_first_turn_rolled_back_when_pair_insert_fails(self):
        with self.sessions() as db:
            with patch.object(db, "commit", side_effect=RuntimeError("模拟提交失败")):
                with self.assertRaises(RuntimeError):
                    DataQaService(db, "17").send(SendMessage(content="异常回滚"))
        self.assertEqual(await self.read("conversations"), {"items": []})
