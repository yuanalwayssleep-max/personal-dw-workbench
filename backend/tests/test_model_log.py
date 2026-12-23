import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from app.agent_engine.context import supervision
from app.agent_engine.telemetry import bind_recorder, current_entry_type, source
from app.agent_engine.telemetry.model_capture import Budget
from app.agent_engine.telemetry.model_usage import CodeModelHttpClient, capture_request_ids
from app.core import schema
from app.core.config import settings
from app.core.database import engine
from app.modules.dashboard.collector import usage_writer
from app.modules.model_log.repository import expire_batch
from app.modules.model_log.query import detail


class LogTest(IsolatedAsyncioTestCase):
    def read_detail(self, request_id):
        with self.db.connect() as conn:
            return detail(conn, request_id)

    @classmethod
    def setUpClass(cls):
        name = "test_log_" + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {name}")

        def drop():
            with engine.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {name} CASCADE")

        cls.addClassCleanup(drop)
        cls.db = create_engine(engine.url, connect_args={"options": f"-csearch_path={name}"})
        cls.addClassCleanup(cls.db.dispose)
        schema.initialize_schema(cls.db)
        schema.check_schema(cls.db)

    async def invoke(self, response, cid=None, kind="agent_task"):
        async with usage_writer(self.db) as sink, CodeModelHttpClient(
                transport=httpx.MockTransport(response)) as client:
            with bind_recorder("17", sink), source(kind, "1", conversation_id=cid), supervision(), capture_request_ids() as ids:
                entry = current_entry_type()
                try:
                    async with client.stream("POST", "https://example.invalid", json={
                        "model": "actual", "password": "private", "messages": [
                            {"content": json.dumps({"用户问题": "hi", "附件": "private"})},
                            {"type": "image_url", "image_url": "private"}]}) as res:
                        await res.aread()
                except (asyncio.CancelledError, httpx.ReadTimeout):
                    pass
        self.assertEqual(sink.budget.count, 0)
        result = self.read_detail(ids[0])
        self.assertEqual(result["entry_type"], entry)
        return result

    async def test_stream(self):
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                for value in ['{"password":', '"private"}']:
                    delta = dict(content="好", tool_calls=[dict(index=0, function=dict(arguments=value))])
                    packet = json.dumps(dict(id="abc", choices=[dict(delta=delta)])).encode()
                    yield b"data: " + packet[:8]
                    yield packet[8:] + b"\n\n"
                yield b"data: [DONE]\n\n"

        row = await self.invoke(lambda _: httpx.Response(200, stream=Stream(), headers={"content-type": "text/event-stream"}))
        self.assertEqual(row["model_name"], "actual")
        self.assertEqual(row["provider_request_id"], "abc")
        msg = row["output_content"]["choices"][0]["message"]
        self.assertEqual(msg["content"], "好好")
        self.assertIn("***", msg["tool_calls"][0]["function"]["arguments"])
        self.assertNotIn("private", str(row))
        self.assertFalse(row["output_truncated"])

    async def test_delete_and_retention(self):
        with self.db.begin() as conn:
            cid = conn.exec_driver_sql("INSERT INTO t_qa_conversation(user_id,title) VALUES ('17','qa') RETURNING id").scalar()
        def reply(_):
            return httpx.Response(200, json={"reasoning_content": "private", "content": "ok"})

        row = await self.invoke(reply, cid)
        self.assertNotIn("private", str(row))
        self.assertEqual(row["output_content"]["content"], "ok")
        self.assertEqual(row["entry_name"], "智能问答")
        with self.db.begin() as conn:
            conn.exec_driver_sql("CREATE TEMP TABLE delayed AS SELECT * FROM t_agent_model_log WHERE conversation_id IS NOT NULL")
            conn.exec_driver_sql("DELETE FROM t_qa_conversation")
            with self.assertRaises(IntegrityError), conn.begin_nested():
                conn.exec_driver_sql("INSERT INTO t_agent_model_log SELECT * FROM delayed")
        self.assertIsNone(self.read_detail(row["request_id"])["compression"])
        row = await self.invoke(reply)
        with patch("app.modules.model_log.repository.datetime") as clock:
            from datetime import datetime, timezone, timedelta
            clock.now.return_value = datetime.now(timezone.utc) + timedelta(days=4000)
            self.assertGreater(expire_batch(self.db), 0)
        self.assertIsNone(self.read_detail(row["request_id"])["compression"])

    async def test_failure_cancel_disable(self):
        for error in (httpx.ReadTimeout, asyncio.CancelledError):
            def fail(_):
                raise error("private")
            row = await self.invoke(fail)
            self.assertEqual(row["error_message"], error.__name__)
            self.assertNotIn("private", str(row))
        with patch.object(settings, "model_log_enabled", False):
            row = await self.invoke(lambda _: httpx.Response(200, json={}))
            self.assertIsNone(row["compression"])
            self.assertEqual(row["status"], "succeeded")

    def test_limits(self):
        with patch.object(settings, "model_log_queue_max_items", 1):
            budget = Budget(settings)
            body = budget.acquire(None)
            self.assertIsNone(budget.acquire(None))
            body.add(0, b"x" * (settings.model_log_max_bytes + 1))
            self.assertTrue(body.partial[0])
            self.assertEqual(body.used, 0)
            body.release()

    async def test_log_api(self):
        from fastapi.testclient import TestClient
        from sqlalchemy.orm import Session
        from app.core.database import get_db
        from app.main import create_app
        from app.modules.auth.models import AuthUser

        from app.agent_engine.telemetry.stage import model_stage
        with model_stage("orchestrator_review", "technical_solution"):
            row = await self.invoke(lambda _: httpx.Response(200, json={"content": "ok"}), kind="workbench_design")
        self.assertEqual(row["business_node_name"], "技术方案设计")
        self.assertEqual(row["call_stage_name"], "主 Agent 复核")
        historical = await self.invoke(lambda _: httpx.Response(200, json={}))
        self.assertEqual(historical["call_stage_name"], "未记录")
        app = create_app()

        def sessions():
            with Session(self.db) as db:
                yield db

        app.dependency_overrides[get_db] = sessions
        client = TestClient(app)
        self.addCleanup(client.close)
        path = "/api/v1/model-logs"
        url = path + "/" + row["request_id"]
        user = AuthUser(id=17, role="user")
        with patch("app.modules.auth.service.authenticate", return_value=user):
            self.assertEqual(client.get(path).status_code, 403)
            self.assertEqual(client.get(url).status_code, 403)
            user.role = "admin"
            result = client.get(path, params=dict(request_id=row["request_id"], model="ACT",
                                                call_stage="orchestrator_review", business_node="technical_solution",
                                                status="succeeded", agent="orchestrator_agent", entry_type="product_design", page_size=1))
            self.assertEqual(result.status_code, 200)
            data = result.json()["data"]
            self.assertEqual(data["total"], 1)
            self.assertNotIn("input_content", data["items"][0])
            self.assertEqual(data["items"][0]["call_stage_name"], "主 Agent 复核")
            for key, other in [("call_stage", "orchestrator_plan"), ("business_node", "product_design")]:
                wrong = client.get(path, params={"request_id": row["request_id"], key: other})
                self.assertEqual(wrong.json()["data"]["total"], 0)
            self.assertEqual(data["items"][0]["entry_name"], "产品设计")
            self.assertEqual(client.get(path, params=dict(request_id=row["request_id"],
                                                         entry_type="data_qa")).json()["data"]["total"], 0)
            self.assertEqual(client.get(path, params={"entry_type": "unknown"}).status_code, 422)
            self.assertEqual(client.get(path, params=dict(request_id=row["request_id"], status="failed")).json()["data"]["total"], 0)
            result = client.get(url)
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(result.json()["data"]["output_content"]["content"], "ok")
            self.assertEqual(client.get(path + "/" + str(uuid4())).status_code, 404)
