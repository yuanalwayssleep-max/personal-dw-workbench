"""首页汇总只在独立 PostgreSQL schema 中验证，不请求外部模型。"""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import schema
from app.core.database import engine, get_db
from app.core.dependencies import get_current_user_id
from app.main import create_app
from app.modules.auth.router import require_user
from app.modules.dashboard.service import BEIJING, overview

NOW = datetime(2027, 1, 8, 12, tzinfo=BEIJING)
MIDNIGHT = NOW.replace(hour=0).astimezone(timezone.utc)


class DashboardTest(TestCase):
    @classmethod
    def setUpClass(cls):
        name = "test_dashboard_" + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {name}")
        cls.addClassCleanup(cls.drop_schema, name)
        cls.db = create_engine(engine.url, connect_args={"options": f"-csearch_path={name}"})
        cls.addClassCleanup(cls.db.dispose)
        schema.initialize_schema(cls.db)

    @staticmethod
    def drop_schema(name):
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {name} CASCADE")

    def setUp(self):
        self.session = self.enterContext(Session(self.db))
        self.sql = lambda query, **params: self.session.execute(text(query), params).scalar()
        self.cid = self.sql("INSERT INTO t_qa_conversation(user_id,title) VALUES ('17','私有会话') RETURNING id")

    def question(self, stamp, cid=None):
        return self.sql("""INSERT INTO t_qa_message (conversation_id, role, content, status, created_at)
            VALUES (:cid, 'user', '私有问题', 'completed', :stamp) RETURNING id""", stamp=stamp, cid=cid or self.cid)

    def execution(self, code, stamp, turn_id=None, owner="17", source="data_qa"):
        return self.sql("""INSERT INTO t_agent_run
            (run_id, source_type, source_id, agent_code, user_id, started_at, status, turn_id)
            VALUES (:id, :source, '1', :code, :owner, :stamp, 'succeeded', :turn_id) RETURNING run_id""",
            id=str(uuid4()), source=source, code=code, owner=owner, stamp=stamp, turn_id=turn_id)

    def call(self, run, stamp, tokens=None, request=None, *, status="succeeded"):
        return self.sql("""INSERT INTO t_agent_model_call
            (run_id, request_id, model_name, started_at, status, input_tokens, output_tokens)
            VALUES (:run, :req, 'test', :stamp, :status, :i, :o) RETURNING request_id""",
            run=run, req=request or str(uuid4()), stamp=stamp, status=status,
            i=tokens[0] if tokens else None, o=tokens[1] if tokens else None)

    def reply(self, stamp, seconds, *, cid=None, status="completed"):
        question = self.question(stamp, cid)
        self.sql("""INSERT INTO t_qa_message
            (conversation_id, role, reply_to_id, status, content, created_at, updated_at)
            VALUES (:cid, 'assistant', :question, :status, :content, :stamp, :finish) RETURNING id""",
            cid=cid or self.cid, question=question, status=status, stamp=stamp,
            content="私有回复" if status == "completed" else None, finish=stamp + timedelta(seconds=seconds))
        return question

    def test_average_reply_time_counts_successful_questions_once(self):
        self.reply(MIDNIGHT - timedelta(seconds=1), 9)
        turn = self.reply(MIDNIGHT, 1.25)
        for agent in ("orchestrator_agent", "chat_agent", "requirement_analysis_agent"):
            self.execution(agent, MIDNIGHT, turn)
        self.reply(MIDNIGHT, 3.5)
        self.reply(MIDNIGHT, 90, status="failed")
        self.reply(MIDNIGHT, 90, status="pending")
        self.reply(MIDNIGHT, -1)
        other = self.sql("INSERT INTO t_qa_conversation(user_id,title) VALUES ('18','另一会话') RETURNING id")
        self.reply(MIDNIGHT, 200, cid=other)
        for period, expected in (("today", 2.38), ("yesterday", 9), ("7d", 4.58), ("30d", 4.58)):
            with self.subTest(period=period):
                self.assertEqual(overview(self.session, "17", period, now=NOW).summary.avg_reply_seconds, expected)

    def test_multiday_agent_retries_and_cross_midnight(self):
        yesterday = MIDNIGHT - timedelta(seconds=1)
        first = self.question(yesterday)
        second = self.question(MIDNIGHT)
        run = self.execution("orchestrator_agent", yesterday, first)
        self.call(run, yesterday, status="failed")
        self.call(run, MIDNIGHT, (5, 3))
        self.execution("orchestrator_agent", yesterday, first)
        self.execution("chat_agent", yesterday, first)
        self.execution("chat_agent", MIDNIGHT, second)
        task = self.execution("code_development_agent", MIDNIGHT, source="workbench")
        self.call(task, MIDNIGHT, (0, 1))
        view = overview(self.session, "17", "7d", now=NOW)
        self.assertEqual(len(view.daily_trend), 7)
        self.assertEqual([day.active_sessions for day in view.daily_trend], [0] * 5 + [1, 1])
        self.assertEqual(view.summary.model_dump(), {
            "avg_reply_seconds": None, "active_sessions": 1, "turns": 2, "active_agents": 3, "model_calls": 3, "missing_usage": 1,
            "input_tokens": 5, "output_tokens": 4, "total_tokens": 9})
        self.assertEqual([(a.agent_code, a.participating_turns, a.run_count) for a in view.agent_ranking],
                         [("chat_agent", 2, 2), ("orchestrator_agent", 1, 2), ("code_development_agent", 0, 1)])
        self.assertEqual([(a.model_calls, a.failed_model_calls) for a in view.agent_ranking], [(0, 0), (2, 1), (1, 0)])
        day = overview(self.session, "17", "today", now=NOW)
        self.assertEqual((day.summary.active_agents, day.summary.model_calls, day.summary.total_tokens), (2, 2, 9))
        self.assertEqual(sum(row.run_count for row in day.agent_ranking), 2)
        self.assertEqual(sum(row.failed_model_calls for row in day.agent_ranking), 0)
        old = overview(self.session, "17", "yesterday", now=NOW)
        self.assertEqual((old.summary.turns, old.summary.missing_usage, old.summary.total_tokens), (1, 1, None))
        self.assertEqual(sum(row.failed_model_calls for row in old.agent_ranking), 1)
        self.assertIsNone(old.daily_trend[0].input_tokens)

    def test_failed_model_calls_use_request_status_independently_of_token_usage(self):
        run = self.execution("chat_agent", MIDNIGHT)
        self.call(run, MIDNIGHT, status="failed")
        self.call(run, MIDNIGHT, (2, 0), status="failed")
        self.call(run, MIDNIGHT, status="succeeded")
        self.call(run, MIDNIGHT, status="cancelled")
        self.call(run, MIDNIGHT, status="running")
        self.call(self.execution("chat_agent", MIDNIGHT, owner="18"), MIDNIGHT, status="failed")
        self.call(self.execution("chat_agent", MIDNIGHT, source="scheduler"), MIDNIGHT, status="failed")
        row = overview(self.session, "17", "today", now=NOW).agent_ranking[0]
        self.assertEqual((row.model_calls, row.failed_model_calls, row.missing_usage), (5, 2, 4))

    def test_privacy_schedules_missing_usage_and_unique_requests(self):
        cid = self.sql("INSERT INTO t_qa_conversation(user_id,title) VALUES ('18','另一个用户') RETURNING id")
        turn = self.question(MIDNIGHT, cid)
        self.call(self.execution("chat_agent", MIDNIGHT, turn, owner="18"), MIDNIGHT, (5, 2))
        self.call(self.execution("chat_agent", MIDNIGHT, source="scheduler"), MIDNIGHT, (4, 3))
        empty = overview(self.session, "17", "30d", now=NOW)
        self.assertEqual((empty.summary.turns, empty.summary.model_calls, empty.summary.total_tokens), (0, 0, 0))
        self.assertEqual(len(empty.daily_trend), 30)
        self.assertEqual(empty.agent_ranking, [])
        run = self.execution("chat_agent", MIDNIGHT)
        req = self.call(run, MIDNIGHT, status="failed")
        with self.assertRaises(IntegrityError), self.session.begin_nested():
            self.call(run, MIDNIGHT, request=req, status="failed")
        row = overview(self.session, "17", "today", now=NOW).agent_ranking[0]
        self.assertEqual((row.model_calls, row.failed_model_calls, row.missing_usage, row.total_tokens), (1, 1, 1, None))

    def test_http_auth_filter_and_response(self):
        now = datetime.now(BEIJING)
        run = self.execution("chat_agent", now, self.reply(now, 2.25))
        self.call(run, now, status="failed")
        self.call(run, now, (3, 1))
        app = create_app()
        client = TestClient(app)
        self.addCleanup(client.close)
        path = "/api/v1/dashboard/ai-overview"
        self.assertEqual(client.get(path).status_code, 401)
        app.dependency_overrides[require_user] = lambda: None
        app.dependency_overrides[get_current_user_id] = lambda: "17"
        app.dependency_overrides[get_db] = lambda: self.session
        self.assertEqual(client.get(path + "?period=3d").status_code, 422)
        response = client.get(path + "?user_id=18")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("私有", response.text)
        body = response.json()["data"]
        self.assertEqual(body["summary"]["turns"], 1)
        self.assertEqual(body["summary"]["avg_reply_seconds"], 2.25)
        agent = body["agent_ranking"][0]
        self.assertEqual((agent["model_calls"], agent["failed_model_calls"]), (2, 1))
        self.assertNotIn("failed_model_calls", body["summary"])
        self.assertNotIn("failed_model_calls", body["daily_trend"][0])
        self.assertTrue(body["metadata"]["partial_history"])
        self.assertEqual(body["metadata"]["period"], "7d")
        self.assertEqual(len(body["daily_trend"]), 7)
