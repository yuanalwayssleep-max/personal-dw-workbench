"""本地传输替身验证模型采集，不访问外部模型或沙箱。"""
import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
import httpx2
from pydantic import SecretStr

from app.agent_engine.telemetry import bind_recorder, source
from app.agent_engine.telemetry.model_usage import CodeModelHttpClient, ModelHttpClient
from app.agent_engine.context import supervision, trace_metadata
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, Orchestrator
from app.core.config import settings


class AgentTelemetryTest(IsolatedAsyncioTestCase):
    async def test_code_task_inherits_turn_without_logging_content(self):
        events = []
        config = settings.model_copy(update=dict(deepseek_api_key=SecretStr("demo-secret"),
            deepseek_base_url="https://example.invalid", deepseek_model="demo"))

        def respond(request):
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"action":"finish","summary":"private-reply"}'}}],
                                              "usage": {"input_tokens": 4, "output_tokens": 9}})

        async def task():
            with source("agent_task", "a1", project_id="p1"):
                return await Orchestrator().run(CodingTask("agent_task", "private-input"),
                                                runtime=CodeRuntime(object(), config, str, AsyncMock()))

        with patch("app.agents.code_development_agent.agent.CodeModelHttpClient",
                   lambda *args, **kwargs: CodeModelHttpClient(*args, transport=httpx.MockTransport(respond), **kwargs)):
            with bind_recorder("17", events.append), source("data_qa", "m2", conversation_id=7, turn_id=9), supervision():
                job = asyncio.create_task(task())
            self.assertEqual(await job, ("private-reply", False))
            self.assertEqual(len(events), 6)
            await task()
            self.assertEqual(len(events), 6)
        self.assertEqual(trace_metadata(), {})
        run, call = events[-1], events[-2]
        self.assertEqual(events[0]["agent_code"], "orchestrator_agent")
        self.assertEqual(run["agent_code"], "code_development_agent")
        self.assertEqual(run["parent_run_id"], events[0]["run_id"])
        self.assertEqual((run["user_id"], run["source_type"], run["project_id"], run["turn_id"]), ("17", "agent_task", "p1", 9))
        self.assertEqual((call["run_id"], call["input_tokens"], call["output_tokens"]), (run["run_id"], 4, 9))
        self.assertEqual(call["call_stage"], "code_development")
        self.assertNotIn("private-", str(events))
        self.assertNotIn("demo-secret", str(events))

    async def test_stream_transparent_and_settled_once(self):
        events = []
        chunks = [b'data: {"usage":{"prompt_tokens":1,"completion_tokens":1}}\n\n',
                  b'data: {"us', b'age":{"prompt_tokens":3,"completion_tokens":4}}\n\ndata: [DONE]\n\n']

        class Stream(httpx2.AsyncByteStream):
            async def __aiter__(self):
                for chunk in chunks:
                    yield chunk

        def respond(request):
            return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Stream())

        async with ModelHttpClient("demo", transport=httpx2.MockTransport(respond)) as client:
            with bind_recorder("17", events.append), source("data_qa", "1"), supervision():
                async with client.stream("POST", "https://example.invalid") as response:
                    self.assertEqual(await response.aread(), b"".join(chunks))
        calls = [e for e in events if "request_id" in e]
        self.assertEqual([e["status"] for e in calls], ["running", "succeeded"])
        self.assertEqual((calls[-1]["input_tokens"], calls[-1]["output_tokens"]), (3, 4))
