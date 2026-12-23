"""真实 ASGI、LangGraph 与 PostgreSQL 集成测试，身份和模型均为本地测试替身。"""
import asyncio
import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx2
from fastapi import HTTPException
from PIL import Image
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.agent_engine import AgentNode, create_chat_model
from app.agent_engine.telemetry.model_usage import ModelHttpClient
from app.agents.chat_agent import create_chat_agent
from app.agents.code_development_agent.chat_node import code_node
from app.agents.orchestrator_agent import build_orchestrator, conversation
from app.agents.requirement_analysis_agent import CHECKPOINT_TYPES, create_requirement_agent
from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.agent_tasks.service import AgentTaskService
from app.modules.dashboard.collector import usage_writer
from app.modules.model_log.models import ModelLog
from app.modules.dashboard.models import AgentModelCall, AgentRun
from app.modules.data_qa.models import QaAttachment, QaConversation, QaMessage
from app.modules.data_qa.schemas import SendMessage
from app.modules.data_qa.service import DataQaService, now, generate_reply, recover_expired
from tests.test_requirement_generation import DocumentModel


class AgentRegistrationTest(IsolatedAsyncioTestCase):
    """直接在内存中编译图，验证扩展入口，无需创建问数会话。"""

    def setUp(self):
        self.chat_agent = create_chat_agent(FakeListChatModel(responses=["通用问答"]))
        self.agent = create_requirement_agent(model=DocumentModel(), checkpointer=InMemorySaver())

    async def test_chat_agent_receives_history_once_and_only_for_general_questions(self):
        graph = build_orchestrator(self.chat_agent, self.agent)
        history = [{"role": "user", "content": "如何去重？"}, {"role": "assistant", "content": "用 DISTINCT"}]
        question = "给我一段 SQL 示例"
        state = {"conversation_id": 1, "history": history, "question": question}
        with patch.object(self.chat_agent, "ainvoke", wraps=self.chat_agent.ainvoke) as invoke:
            result = await conversation(graph, state, "test-general")
            self.assertEqual((result["agent_name"], result["answer"]), ("general", "通用问答"))
            await conversation(graph, {**state, "question": "生成产品设计"}, "test-doc")
            invoke.assert_awaited_once_with({"messages": [*history, {"role": "user", "content": question}]}, durability="exit")

    async def test_chat_agent_cannot_return_the_question_as_its_reply(self):
        graph = build_orchestrator(self.chat_agent, self.agent)
        with patch.object(self.chat_agent, "ainvoke", return_value={"messages": [HumanMessage(content="你好")]}):
            with self.assertRaisesRegex(ValueError, "未返回助手消息"):
                await conversation(graph, {"conversation_id": 1, "history": [], "question": "你好"})

    async def test_first_matching_extension_wins_and_registries_are_independent(self):
        first = AsyncMock(return_value="优先匹配")
        second = AsyncMock(return_value="备用回复")
        nodes = [AgentNode("metric", lambda _: True, first), AgentNode("model", lambda _: True, second)]
        graph = build_orchestrator(self.chat_agent, self.agent, extra_nodes=nodes)
        original = build_orchestrator(self.chat_agent, self.agent)
        state = {"conversation_id": 1, "history": [], "question": "生成产品设计"}
        result = await conversation(graph, state, "test-general")
        self.assertEqual((result["agent_name"], result["answer"]), ("metric", "优先匹配"))
        first.assert_awaited_once()
        second.assert_not_awaited()
        self.assertEqual((await conversation(original, state, "original"))["agent_name"], "requirement")

    def test_invalid_names_fail_when_compiling(self):
        for name in ("general", "requirement", "question", "__start__", "__end__", "bad name", "x" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                node = AgentNode(name, lambda _: True, AsyncMock())
                build_orchestrator(self.chat_agent, self.agent, extra_nodes=[node])


class DataQaTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = "test_qa_" + uuid4().hex
        with engine.begin() as connection:
            connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        self.addCleanup(self.drop_schema, schema)
        isolated = create_engine(settings.database_url, connect_args={"options": f"-csearch_path={schema}"})
        self.addCleanup(isolated.dispose)
        Base.metadata.create_all(isolated, tables=[QaConversation.__table__, QaMessage.__table__, QaAttachment.__table__])
        self.sessions = sessionmaker(isolated, autoflush=False)
        self.app = create_app()
        from app.modules.auth.router import require_user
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
        self.saver = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))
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
        self.app.state.orchestrator_agent = build_orchestrator(
            create_chat_agent(FakeListChatModel(responses=["普通回复"])), self.agent,
            checkpointer=self.saver, extra_nodes=[AgentNode("metric", lambda s: s["question"].startswith("指标"), specialist)],
        )

    async def send(self, content, cid=None):
        response = await self.client.post("messages", json={"content": content})
        self.assertEqual(response.status_code, 202, response.text)
        turn = response.json()["data"]
        if cid is not None:
            self.assertEqual(turn["conversation"]["id"], cid)
        self.assertEqual(turn["reply"]["status"], "pending")
        self.assertEqual(turn["reply"]["reply_to_id"], turn["question"]["id"])
        return turn

    async def read(self, path, **kwargs):
        response = await self.client.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["data"]

    async def upload(self, name, data, status=200):
        response = await self.client.post("http://test/api/v1/qa/attachment/upload", files={"file": (name, data)})
        self.assertEqual(response.status_code, status, response.text)
        if status == 200:
            return response.json()["data"]

    def attachment_dir(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(settings, "dev_qa_attachment_root", root))
        self.enterContext(patch.object(settings, "qa_image_input", "inline"))
        return root

    async def test_attachment_permissions_validation_and_binding(self):
        root = self.attachment_dir()
        await self.upload("movie.mp4", b"x", 422)
        await self.upload("../invalid.md", b"x", 422)
        await self.upload("fake.jpg", b"invalid", 422)
        await self.upload("big.txt", b"x" * (10 * 1024 * 1024 + 1), 413)
        self.assertFalse(list(root.iterdir()))
        with self.sessions() as db, patch.object(db, "commit", side_effect=RuntimeError("模拟提交失败")):
            from app.modules.data_qa.attachments import AttachmentService
            with self.assertRaises(HTTPException):
                AttachmentService(db, "17").upload("cleanup.txt", b"demo")
        self.assertFalse(list(root.iterdir()))
        item = await self.upload("report.txt", b"private")
        key = item["attachmentId"]
        self.identity = 18
        preview = f"http://test/api/v1/qa/attachment/{key}/preview"
        self.assertEqual((await self.client.get(preview)).status_code, 403)
        def send(ids):
            return self.client.post("messages", json={"attachmentIds": ids})

        self.assertEqual((await send([key])).status_code, 403)
        self.assertIsNone((await self.read("conversation"))["conversation"])
        self.identity = 17
        self.assertEqual((await send([key] * 4)).status_code, 422)
        self.assertEqual((await send([key, key])).status_code, 422)
        self.assertEqual((await send([key, str(uuid4())])).status_code, 403)
        model = FakeListChatModel(responses=["成功"])
        self.app.state.orchestrator_agent = build_orchestrator(create_chat_agent(model), self.agent, model=model, checkpointer=self.saver)
        self.assertEqual((await send([key])).status_code, 202)
        self.assertEqual((await send([key])).status_code, 409)
        messages = (await self.read("conversation"))["messages"]
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[1]["content"], "成功")
        await self.client.delete("conversation/messages")
        self.assertFalse(list(root.iterdir()))
        self.assertEqual((await self.client.get(preview)).status_code, 404)

    async def test_attachment_multimodal_history_retry_and_fallback(self):
        self.attachment_dir()
        requests = []

        def respond(request):
            payload = json.loads(request.content)
            requests.append(payload)
            if len(requests) in (1, 3):
                return httpx2.Response(401 if len(requests) == 1 else 413, json={"error": {"message": "test"}})
            return httpx2.Response(200, json={
                "id": "demo", "model": "test-qa", "created": 1, "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "已阅读"}, "finish_reason": "stop"}],
            })

        self.enterContext(patch.object(settings, "deepseek_api_key", SecretStr("demo")))
        self.enterContext(patch.object(settings, "deepseek_base_url", "https://example.invalid/v1"))
        self.enterContext(patch.object(settings, "deepseek_model", "test-shared"))
        client = await self.enterAsyncContext(ModelHttpClient(transport=httpx2.MockTransport(respond)))
        model = create_chat_model(settings=settings, http_client=None, http_async_client=client)
        self.app.state.orchestrator_agent = build_orchestrator(
            create_chat_agent(model), self.agent, model=model, checkpointer=self.saver)
        image = BytesIO()
        Image.new("RGB", (2500, 200)).save(image, "PNG")
        pic = await self.upload("photo.png", image.getvalue())
        preview = await self.client.get("http://test" + pic["previewUrl"])
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(Image.open(BytesIO(preview.content)).width, 2048)
        doc = await self.upload("data.md", ("private-marker" + "x" * 8100 + "not-visible").encode())
        blank = await self.upload("empty.txt", b"  ")
        self.assertEqual(blank["extractStatus"], "empty")
        items = [doc, blank, pic]
        turn = await self.client.post("messages", json={"attachmentIds": [x["attachmentId"] for x in items]})
        self.assertEqual(turn.status_code, 202, turn.text)
        data = turn.json()["data"]
        self.assertEqual(data["question"]["content"], "请阅读附件内容")
        self.assertEqual(data["question"]["attachments"], items)
        self.assertIn("未能识别文字", data["attachmentTip"])
        path = f"messages/{data['reply']['id']}"
        self.assertEqual((await self.read(path))["message"]["status"], "failed")
        self.assertEqual((await self.client.post(path + "/retry")).status_code, 202)
        self.assertEqual((await self.read(path))["message"]["content"], "已阅读")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[1]["model"], settings.deepseek_model)
        content = requests[1]["messages"][-1]["content"]
        self.assertIn("private-marker", content[0]["text"])
        self.assertNotIn("not-visible", content[0]["text"])
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        new_pic = await self.upload("again.png", image.getvalue())
        response = await self.client.post("messages", json={"content": "新问题", "attachmentIds": [new_pic["attachmentId"]]})
        after = await self.read("messages/" + str(response.json()["data"]["reply"]["id"]))
        self.assertEqual(after["message"]["status"], "completed")
        self.assertIn("暂不支持图片", after["attachmentTip"])
        self.assertEqual(len(requests), 4)
        self.assertNotIn("private-marker", str(requests[2:]))
        self.assertNotIn("base64", str(requests[3]))
        self.assertIn("again.png", str(requests[3]))
        history = (await self.read("conversation"))["messages"]
        self.assertEqual(history[0]["attachments"], items)
        self.assertIn("暂不支持图片", history[2]["attachmentTip"])
        self.assertNotIn("private-marker", str(history))
        self.assertNotIn("private-marker", str(self.saver.blobs))
        self.assertNotIn("data:image/png;base64", str(self.saver.blobs))
        with patch.object(settings, "qa_image_input", "disabled"):
            last = await self.upload("off.png", image.getvalue())
            response = await self.client.post("messages", json={"attachmentIds": [last["attachmentId"]]})
            self.assertIn("暂不支持图片", response.json()["data"]["attachmentTip"])
            self.assertEqual(len(requests), 5)
            self.assertNotIn("base64", str(requests[-1]))
            self.assertIn("off.png", str(requests[-1]))
        self.assertEqual({req["model"] for req in requests}, {"test-shared"})

    async def test_background_usage_counts_sdk_retries_once_per_request(self):
        with self.sessions() as db:
            isolated = db.get_bind()
        Base.metadata.create_all(isolated, tables=[AgentRun.__table__, AgentModelCall.__table__, ModelLog.__table__])
        attempts = []

        def respond(request):
            attempts.append(json.loads(request.content)["model"])
            if len(attempts) == 1:
                return httpx2.Response(503, headers={"retry-after-ms": "1"}, json={"error": "busy"})
            return httpx2.Response(200, json={
                "id": "test", "model": "demo", "object": "chat.completion", "created": 1,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "成功"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            })

        self.enterContext(patch.object(settings, "deepseek_model", "demo"))
        self.enterContext(patch.object(settings, "deepseek_api_key", SecretStr("test-only")))
        self.enterContext(patch.object(settings, "deepseek_base_url", "https://example.invalid/v1"))
        async with (usage_writer(isolated) as writer,
                    ModelHttpClient(transport=httpx2.MockTransport(respond), trust_env=False) as client):
            self.app.state.usage_writer = writer
            model = create_chat_model(settings=settings, http_client=None, http_async_client=client)
            supervisor = FakeListChatModel(responses=['{"plan":[{"role":"general","task":"回答"}]}', '{"deliver":[1]}'])
            self.app.state.orchestrator_agent = build_orchestrator(
                create_chat_agent(model, checkpointer=self.saver), self.agent, model=supervisor, checkpointer=self.saver)
            turn = await self.send("普通问题")
        self.assertEqual(attempts, ["demo", "demo"])
        with self.sessions() as db:
            runs = db.scalars(select(AgentRun).order_by(AgentRun.started_at)).all()
            self.assertEqual([r.agent_code for r in runs], ["orchestrator_agent", "chat_agent"])
            self.assertEqual({(r.user_id, r.turn_id, r.status) for r in runs}, {("17", turn["question"]["id"], "succeeded")})
            self.assertEqual(runs[1].parent_run_id, runs[0].run_id)
            calls = db.scalars(select(AgentModelCall).order_by(AgentModelCall.started_at)).all()
            logs = db.scalars(select(ModelLog)).all()
            self.assertEqual({l.request_id for l in logs}, {c.request_id for c in calls})
            self.assertEqual({l.http_status for l in logs}, {503, 200})
            self.assertEqual({l.conversation_id for l in logs}, {runs[1].conversation_id})
            self.assertEqual({c.run_id for c in calls}, {runs[1].run_id})
            self.assertEqual({c.model_name for c in calls}, {"demo"})
            self.assertEqual([(c.status, c.input_tokens, c.output_tokens) for c in calls],
                             [("failed", None, None), ("succeeded", 5, 3)])
            self.assertEqual(db.scalar(select(func.count()).where(QaMessage.role == "user")), 1)

    async def test_end_to_end_history_and_extension(self):
        self.assertEqual((await self.read("conversation"))["messages"], [])
        first = await self.send("   " + "订单统计" * 6 + "  ")
        cid = first["conversation"]["id"]
        self.assertEqual(first["conversation"]["title"], "智能问答")
        self.assertNotIn("user_id", first["conversation"])
        path = "conversation"
        poll = await self.read(f"messages/{first['reply']['id']}")
        self.assertEqual(poll["message"]["content"], "普通回复")
        await self.send("指标的口径", cid)
        self.assertEqual(self.seen[0]["history"], [
            {"role": "user", "content": "订单统计" * 6}, {"role": "assistant", "content": "普通回复"},
        ])
        await self.send("指标复核", cid)
        rows = (await self.read(path))["messages"]
        self.assertEqual([m["role"] for m in rows], ["user", "assistant"] * 3)
        self.assertEqual(rows[-1]["agent_name"], "metric")
        self.assertTrue((await self.client.delete("conversation/messages")).json()["data"]["cleared"])
        self.assertEqual(list(self.saver.list(None)), [])
        self.assertIsNone((await self.read(path))["conversation"])
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(QaMessage).where(QaMessage.conversation_id == cid)), 0)

    async def test_code_agent_uses_login_and_keeps_credentials_and_task_history_out_of_chat_model(self):
        service = AgentTaskService(settings.psycopg_database_url.get_secret_value())
        service.create = AsyncMock(return_value={"task_id": "demo", "status": "running"})
        service.cancel = AsyncMock(return_value={"task_id": "demo", "status": "cancelled"})
        self.app.state.orchestrator_agent = build_orchestrator(
            create_chat_agent(FakeListChatModel(responses=["普通回复"])), self.agent, extra_nodes=[code_node(service.command)],
        )
        payload = {"requirement": "按需求文档修正测试", "repo_url": "https://example.com/demo.git"}
        secret = {"llm": {"api_key": "test-only-secret"}}
        rejected = await self.client.post("messages", json={"content": "/code_agent " + json.dumps(payload | secret)})
        self.assertEqual(rejected.status_code, 422)
        self.assertNotIn("test-only-secret", rejected.text)
        self.assertEqual((await self.read("conversation"))["messages"], [])
        first = await self.send("/code_agent " + json.dumps(payload))
        cid = first["conversation"]["id"]
        self.assertEqual(service.create.await_args.args[0], str(self.identity))
        self.assertEqual(service.create.await_args.args[1].requirement, payload["requirement"])
        await self.send("/code_agent cancel demo", cid)
        service.cancel.assert_awaited_once_with(str(self.identity), "demo")
        specialist = AsyncMock(return_value="核对完成")
        self.set_graph(specialist)
        await self.send("指标问题", cid)
        self.assertEqual(specialist.await_args.args[0]["history"], [])

    async def test_requirements_have_isolated_child_checkpoints(self):
        first = await self.send("分析需求，编写订单产品设计")
        cid = first["conversation"]["id"]
        await self.send("补充日期范围", cid)
        await self.send("生成技术方案", cid)
        await self.send("生成验收标准", cid)
        docs = [json.loads(text) for text in self.documents.seen]
        self.assertEqual([doc["node_code"] for doc in docs],
                         ["product_design", "product_design", "technical_solution", "acceptance_criteria"])
        self.assertEqual(docs[1]["history"][0]["content"], first["question"]["content"])
        replies = (await self.read("conversation"))["messages"][1::2]
        self.assertTrue(all(m["status"] == "completed" and m["agent_name"] == "requirement" for m in replies))
        self.assertIn("验收条目", replies[-1]["content"])
        configs = [row.config["configurable"] for row in self.saver.list(None)]
        self.assertEqual(len({c["thread_id"] for c in configs}), 4)
        self.assertTrue(any(c["checkpoint_ns"].startswith("requirement:") for c in configs))
        self.assertIs(self.agent.checkpointer, self.saver)

    async def test_validation_and_authentication(self):
        self.identity = None
        response = await self.client.get("conversation?user_id=17", headers={"X-User-ID": "17"})
        self.assertEqual(response.status_code, 401)
        self.identity = 17
        for body in ({"content": " "}, {"content": "问" * 1001}, {"content": "x", "user_id": 18}):
            self.assertEqual((await self.client.post("messages", json=body)).status_code, 422)
        self.assertEqual((await self.read("conversation"))["messages"], [])
        turn = await self.send(" 问" + "句" * 999 + " ")
        self.assertEqual((await self.client.get("conversations")).status_code, 404)
        self.assertEqual((await self.client.post("messages", json={"conversation_id": 1, "content": "x"})).status_code, 422)
        self.app.state.orchestrator_agent = None
        self.assertEqual((await self.client.post("messages", json={"content": "问"})).status_code, 503)
        self.assertEqual(len((await self.read("conversation"))["messages"]), 2)

    async def test_every_read_and_write_is_scoped_to_owner(self):
        turn = await self.send("我的问题")
        cid = turn["conversation"]["id"]
        path = "conversation"
        message = f"messages/{turn['reply']['id']}"
        self.identity = "other"
        self.assertEqual((await self.read("conversation"))["messages"], [])
        await self.send("别人的提问")
        for response in (await self.client.get(message), await self.client.post(message + "/retry")):
            self.assertEqual(response.status_code, 404)
        self.assertTrue((await self.client.delete("conversation/messages")).json()["data"]["cleared"])
        self.identity = 17
        self.assertEqual(len((await self.read(path))["messages"]), 2)

    async def test_paging_and_concurrent_first_send(self):
        def submit():
            with self.sessions() as db:
                try:
                    DataQaService(db, "17").send(SendMessage(content="首问"))
                    return 202
                except HTTPException as exc:
                    return exc.status_code
        self.assertCountEqual(await asyncio.gather(asyncio.to_thread(submit), asyncio.to_thread(submit)), [202, 409])
        with self.sessions.begin() as db:
            cid = db.scalar(select(QaConversation.id))
            db.add_all([QaMessage(conversation_id=cid, role="user", content=str(i), status="completed",
                                  created_at=now(), updated_at=now()) for i in range(50)])
        page = await self.read("conversation")
        self.assertEqual(len(page["messages"]), 50)
        self.assertTrue(page["has_more"])
        older = await self.read("conversation", params={"before_id": page["messages"][0]["id"]})
        self.assertFalse(older["has_more"])
        self.assertEqual(len(older["messages"]), 2)
        self.assertEqual(page["pending_id"], older["messages"][1]["id"])
        self.assertLess(older["messages"][-1]["id"], page["messages"][0]["id"])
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
        path = f"messages/{mid}"
        failed = (await self.read(path))["message"]
        self.assertEqual((failed["status"], failed["content"]), ("failed", None))
        await self.send("后来的提问", cid)
        response = await self.client.post(path + "/retry")
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["data"]["reply"]["id"], mid)
        threads = {row.config["configurable"]["thread_id"] for row in self.saver.list(None)}
        self.assertEqual(len(threads), 4)
        self.assertEqual(self.seen[0]["history"], self.seen[1]["history"])
        self.assertEqual(self.seen[1]["question"], "指标问题")
        rows = (await self.read("conversation"))["messages"]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[3]["content"], "恢复成功")
        self.assertEqual((await self.client.post(path + "/retry")).status_code, 409)
        self.assertEqual((await self.client.post(f"messages/{turn['question']['id']}/retry")).status_code, 409)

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
            path = "conversation"
            rows = (await self.read(path))["messages"]
            self.assertEqual(rows[1]["status"], "pending")
            response = await self.client.post("messages", json={"content": "再次提问"})
            self.assertEqual(response.status_code, 409)
            self.assertEqual((await self.client.delete("conversation/messages")).status_code, 200)
        finally:
            finish.set()
            await request
        self.assertEqual(list(self.saver.list(None)), [])
        self.assertEqual((await self.read("conversation"))["messages"], [])

    async def test_timeout_and_recovery_after_interruption(self):
        async def blocked(state):
            await asyncio.Event().wait()

        self.set_graph(blocked)
        with patch("app.modules.data_qa.service.REPLY_TIMEOUT", 0.02):
            turn = await self.send("指标超时")
        cid = turn["conversation"]["id"]
        self.assertEqual((await self.read("conversation"))["messages"][1]["status"], "failed")
        with self.sessions() as db:
            attempt = DataQaService(db, "17").send(SendMessage(content="服务中断"))
            db.get(QaMessage, attempt.reply.id).updated_at = now() - timedelta(minutes=5)
            db.commit()
        path = f"messages/{attempt.reply.id}"
        self.assertEqual((await self.read(path))["message"]["status"], "failed")
        self.assertEqual((await self.client.post(path + "/retry")).status_code, 202)
        self.assertEqual((await self.read(path))["message"]["status"], "completed")

    async def test_expiry_boundary_and_late_retry_cannot_replay_or_overwrite(self):
        with self.sessions() as db:
            turn = DataQaService(db, "17").send(SendMessage(content="回收旧尝试"))
        stamp = turn.reply.updated_at + timedelta(seconds=130)
        with self.sessions.begin() as db:
            self.assertEqual(recover_expired(db, stamp - timedelta(microseconds=1), 5), 0)
            self.assertEqual(recover_expired(db, stamp, 5), 1)
            self.assertEqual(recover_expired(db, stamp, 5), 0)
        with self.sessions() as db:
            service = DataQaService(db, "17")
            retry = service.retry(turn.reply.id)
        graph = AsyncMock()
        await generate_reply(self.sessions, graph, "17", turn)
        graph.run.assert_not_awaited()
        with self.sessions() as db:
            DataQaService(db, "17").finish(turn, {"answer": "迟到", "agent_name": "qa"})
            self.assertEqual(db.get(QaMessage, turn.reply.id).status, "pending")
        with self.sessions() as db:
            DataQaService(db, "17").finish(retry, {"answer": "新回复", "agent_name": "qa"})
            self.assertEqual(db.get(QaMessage, turn.reply.id).content, "新回复")

    async def test_first_turn_rolled_back_when_pair_insert_fails(self):
        with self.sessions() as db:
            with patch.object(db, "commit", side_effect=RuntimeError("模拟提交失败")):
                with self.assertRaises(RuntimeError):
                    DataQaService(db, "17").send(SendMessage(content="异常回滚"))
        self.assertEqual((await self.read("conversation"))["messages"], [])
