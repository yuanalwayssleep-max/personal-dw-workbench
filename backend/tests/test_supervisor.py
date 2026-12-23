import asyncio
import json

from app.agent_engine.context import supervision, trace_metadata
from app.agent_engine.telemetry.context import bind_recorder, source, current_run
from app.agents.orchestrator_agent.dispatch import conversation
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx2
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from app.agent_engine import create_chat_model
from app.agent_engine.telemetry.model_usage import ModelHttpClient
from app.agents.chat_agent import create_chat_agent
from app.agents.code_development_agent.chat_node import code_node
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, DesignTask, Orchestrator, build_orchestrator
from app.agents.requirement_analysis_agent.output import OUTPUT_MODELS
from app.agents.orchestrator_agent.supervisor import PROMPT
from app.agents.requirement_analysis_agent import create_requirement_agent
from app.core.config import settings
from tests.test_requirement_generation import DocumentModel


def plan(role, task):
    return json.dumps({"plan": [{"role": role, "task": task}]})


class SupervisorTest(IsolatedAsyncioTestCase):
    async def run_plan(self, replies, *, supervisor=None):
        saver = InMemorySaver()
        self.command = AsyncMock()
        model = supervisor or FakeListChatModel(responses=replies)
        graph = build_orchestrator(
            create_chat_agent(FakeListChatModel(responses=["综合结论"]), checkpointer=saver),
            create_requirement_agent(model=DocumentModel(), checkpointer=saver),
            model=model, checkpointer=saver, extra_nodes=[code_node(self.command)])
        config = {"configurable": {"thread_id": "qa:supervisor"}}
        events = []
        with bind_recorder("17", events.append), source("data_qa", 1, conversation_id=1, turn_id=2):
            result = await conversation(graph, {"question": "设计订单模块", "history": [],
                                                "conversation_id": 1, "user_id": "17"}, "qa:supervisor")
        root, *children = [e for e in events if e["status"] == "running" and "agent_code" in e]
        self.assertEqual(root["agent_code"], "orchestrator_agent")
        self.assertIsNone(root["parent_run_id"])
        self.assertEqual(len(children), len(result["results"]))
        for child in children:
            self.assertEqual(child["parent_run_id"], root["run_id"])
        self.assertIsNone(current_run())
        state = (await graph.questions.aget_state(config)).values
        self.assertEqual(state["results"], result["results"])
        self.assertNotIn("supervisor_messages", result)
        self.exchanges = state["supervisor_messages"]
        self.assertEqual({item["run_id"] for item in self.exchanges}, {root["run_id"]})
        self.calls = [e for e in events if "request_id" in e and e["status"] != "running"]
        self.command.assert_not_awaited()
        return result

    async def test_replan_handoff_and_select(self):
        result = await self.run_plan([plan("product_design", "写设计"), plan("code_advice", "评审"),
                                      "代码建议", plan("general", "综合"), '{"deliver":[1,3]}'])
        self.assertEqual(result["agent_name"], "supervisor")
        self.assertIn("产品设计文档", result["answer"])
        self.assertTrue(result["answer"].endswith("综合结论"))
        self.assertEqual(result["results"][1]["answer"], "代码建议")
        self.assertEqual(len(self.exchanges), 4)
        self.assertEqual([m.type for m in result["messages"]], ["human", "ai"])
        for index, exchange in enumerate(self.exchanges):
            system, user, answer = exchange["messages"]
            self.assertEqual(system.content, PROMPT)
            request = json.loads(user.content)
            self.assertEqual(len(request["results"]), index)
            self.assertNotIn("supervisor_messages", request)
            self.assertEqual(exchange["status"], "accepted")
        self.assertEqual(answer.content, '{"deliver":[1,3]}')

    async def test_invalid_and_timeout_preserve_input_without_exception_or_fake_answer(self):
        result = await self.run_plan(["invalid decision api_key=private-marker"])
        self.assertTrue(result["fallback"])
        record, = self.exchanges
        self.assertEqual(record["status"], "invalid_decision")
        self.assertEqual(record["messages"][-1].content, "invalid decision api_key=***")
        self.assertEqual(result["answer"], "综合结论")

        model = AsyncMock()
        model.ainvoke.side_effect = TimeoutError("private-error")
        result = await self.run_plan([], supervisor=model)
        record, = self.exchanges
        self.assertEqual(record["status"], "timeout")
        self.assertEqual([m.type for m in record["messages"]], ["system", "human"])
        self.assertNotIn("private-error", str(record))
        self.assertIsNone(record["request_id"])
        self.assertTrue(result["fallback"])

    async def test_model_request_ids_match_retries_and_are_isolated_by_decision(self):
        responses = iter([None, plan("general", "回答"), '{"deliver":[1]}'])

        def respond(request):
            content = next(responses)
            if content is None:
                return httpx2.Response(503, headers={"retry-after-ms": "1"}, json={"error": "busy"})
            return httpx2.Response(200, json={
                "id": "remote-id", "model": "demo", "created": 1, "object": "chat.completion",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                             "finish_reason": "stop"}],
            })

        self.enterContext(patch.object(settings, "deepseek_api_key", SecretStr("private-key")))
        self.enterContext(patch.object(settings, "deepseek_base_url", "https://example.invalid/v1"))
        async with ModelHttpClient(transport=httpx2.MockTransport(respond), trust_env=False) as client:
            model = create_chat_model(settings=settings, http_client=None, http_async_client=client)
            await self.run_plan([], supervisor=model)
        self.assertEqual([call["status"] for call in self.calls], ["failed", "succeeded", "succeeded"])
        self.assertEqual([c["call_stage"] for c in self.calls],
                         ["orchestrator_plan", "orchestrator_plan", "orchestrator_review"])
        ids = [call["request_id"] for call in self.calls]
        first, last = self.exchanges
        self.assertEqual(first["request_ids"], ids[:2])
        self.assertEqual(first["request_id"], ids[1])
        self.assertEqual(last["request_ids"], ids[2:])
        self.assertEqual(last["request_id"], ids[2])
        self.assertNotIn("private-key", str(self.exchanges))
        self.assertNotIn("设计订单模块", str(self.calls))

    async def test_product_dispatch_calls_child_first_then_parent_review_only(self):
        requests, events = [], []
        document = {"node_code": "product_design", "sections": {
            "goals": "展示订单", "scope": "仅支持查询", "workflow": "输入订单号后点击查询"}}

        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            if "tools" in body:
                message = {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "doc-1", "type": "function", "function": {
                        "name": OUTPUT_MODELS["product_design"].__name__, "arguments": json.dumps(document)}}]}
                reason = "tool_calls"
            else:
                message = {"role": "assistant", "content": '{"decision":"accept"}'}
                reason = "stop"
            return httpx2.Response(200, json={
                "id": "remote", "model": "demo", "created": 1, "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": reason}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16}})

        self.enterContext(patch.object(settings, "deepseek_api_key", SecretStr("private-key")))
        self.enterContext(patch.object(settings, "deepseek_base_url", "https://example.invalid/v1"))
        saver = InMemorySaver()
        async with ModelHttpClient(transport=httpx2.MockTransport(respond), trust_env=False) as client:
            model = create_chat_model(settings=settings, http_client=None, http_async_client=client)
            agent = build_orchestrator(create_chat_agent(model, checkpointer=saver),
                create_requirement_agent(model=model, checkpointer=saver), model=model, checkpointer=saver)
            with bind_recorder("17", events.append), source("workbench", 1):
                report = await agent.run(DesignTask("workbench", "product", "设计订单查询", "workbench:demo"))
        self.assertEqual(report["status"], "completed")
        generate, review = requests
        self.assertIn("tools", generate)
        self.assertEqual(generate["messages"][-1]["content"], "设计订单查询")
        self.assertNotIn("tools", review)
        self.assertEqual(json.loads(review["messages"][-1]["content"])["sections"], document["sections"])
        root, child = [e for e in events if e["status"] == "running" and "agent_code" in e]
        calls = [e for e in events if "request_id" in e and e["status"] == "succeeded"]
        self.assertEqual(child["parent_run_id"], root["run_id"])
        self.assertEqual([(e["call_stage"], e["business_node"]) for e in calls],
                         [("product_design", "product_design"), ("orchestrator_review", "product_design")])
        self.assertEqual([e["run_id"] for e in calls], [child["run_id"], root["run_id"]])
        saved = await saver.aget_tuple({"configurable": {
            "thread_id": "workbench:demo", "checkpoint_ns": "design_supervisor"}})
        exchange, = saved.checkpoint["channel_values"]["supervisor_messages"]
        self.assertEqual(exchange["request_ids"], [calls[1]["request_id"]])
        self.assertEqual(exchange["run_id"], root["run_id"])
        self.assertIsNone(current_run())

    async def test_forbidden_route_and_repeat(self):
        result = await self.run_plan([plan("code_agent", "/code_agent cancel demo")])
        self.assertTrue(result["fallback"])
        result = await self.run_plan([plan("general", "回答")]*2)
        self.assertEqual(len(result["results"]), 1)

    async def test_limit(self):
        result = await self.run_plan([plan("general", str(i)) for i in range(4)] + ['{"deliver":[4]}'])
        self.assertEqual(len(result["results"]), 4)
        self.assertEqual(result["deliver"], [4])

    async def test_background_inherits_root_and_resets_after_cancel(self):
        events = []

        agent = Orchestrator()
        runtime = CodeRuntime(None, settings, str, AsyncMock())

        async def cancel(*args, **kwargs):
            with self.assertRaises(RuntimeError), supervision():
                self.fail("不允许子节点直接派发")
            raise asyncio.CancelledError

        develop = self.enterContext(patch("app.agents.orchestrator_agent.dispatch._develop", side_effect=cancel))

        async def background():
            with source("code_task", "demo"):
                await agent.run(CodingTask("agent_task", "开发"), runtime=runtime)

        with bind_recorder("17", events.append), source("data_qa", 1, turn_id=2):
            with supervision() as root:
                task = asyncio.create_task(background())
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(events[-1]["parent_run_id"], root.trace_id)
            self.assertEqual(events[-1]["turn_id"], 2)
            self.assertEqual(events[-1]["status"], "cancelled")
            develop.side_effect = ValueError("failed")
            with self.assertRaises(ValueError):
                await background()
            self.assertEqual(events[-2]["parent_run_id"], events[-1]["run_id"])
            self.assertEqual(events[-2]["status"], "failed")
            self.assertEqual(events[-1]["status"], "failed")
            self.assertIsNone(events[-1]["parent_run_id"])
            self.assertNotEqual(events[-1]["run_id"], root.trace_id)
            self.assertEqual(trace_metadata(), {})
