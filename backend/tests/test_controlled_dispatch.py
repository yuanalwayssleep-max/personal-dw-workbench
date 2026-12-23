"""主 Agent 的受控派发、审核和失败边界。仅使用内存替身。"""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.agent_engine.context import checkpoint_thread, supervised_child, trace_metadata
from app.agent_engine.telemetry import bind_recorder, source
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, Conversation, DesignTask, Orchestrator
from app.agents.orchestrator_agent.controlled import DocumentRejected
from app.agents.orchestrator_agent.design_supervisor import SupervisionError
from app.infrastructure.docker.client import SandboxError


def design_model():
    return SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text='{"decision":"accept"}')))


def product(scope="仅支持查询"):
    return {"structured_response": {"node_code": "product_design", "sections": {
        "goals": "帮助定位订单", "scope": scope, "workflow": "输入订单号后点击查询"}}}


class ControlledDispatchTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.docs = SimpleNamespace(ainvoke=AsyncMock())
        self.agent = Orchestrator(documents=self.docs, model=design_model())
        self.design = DesignTask("workbench", "product", "设计查询", "workbench:demo")
        self.code = CodingTask("agent_task", "修改查询", "code:task:demo:1")
        self.runtime = CodeRuntime(object(), object(), str, AsyncMock())
        self.events = []
        self.enterContext(bind_recorder("17", self.events.append))
        self.enterContext(source("workbench", 2, project_id="p1"))

    async def test_deny_invalid_entry_or_runtime_before_delegation(self):
        for task, runtime in [
            (DesignTask("workbench", "release", "发布"), None),
            (DesignTask("requirement", "requirement_proposal", "跳过建议"), None),
            (CodingTask("data_qa", "写文件"), self.runtime),
            (self.code, None), (self.design, self.runtime),
            (Conversation({"question": "修改"}), self.runtime),
            ({"agent": "code_development_agent"}, None),
        ]:
            with self.assertRaises(ValueError):
                await self.agent.run(task, runtime=runtime)
        self.docs.ainvoke.assert_not_awaited()
        self.agent.model.ainvoke.assert_not_awaited()
        self.assertFalse(any(e["parent_run_id"] for e in self.events))
        with self.assertRaises(RuntimeError), supervised_child("chat_agent", action="conversation:general"):
            self.fail("禁止独立建立子执行")

    async def test_revise_once_under_one_root_with_original_thread_and_input(self):
        self.docs.ainvoke.side_effect = [product("待补充。"), product()]
        with self.assertLogs("uvicorn.error.workbench", "INFO") as logs:
            report = await self.agent.run(self.design)
        self.assertIn("decision=revise", logs.output[0])
        self.assertIn("decision=accept", logs.output[1])
        self.assertNotIn(self.design.instruction, str(logs.output))
        self.assertEqual(report["status"], "completed")
        self.assertIn("仅支持查询", report["document_markdown"])
        first, second = self.docs.ainvoke.await_args_list
        correction = second.args[0]["messages"][0]["content"]
        self.assertIn("需求范围", correction)
        self.assertTrue(correction.endswith(self.design.instruction))
        root, child, retry = [e for e in self.events if e["status"] == "running"]
        self.assertEqual(root["agent_code"], "orchestrator_agent")
        self.assertNotEqual(child["run_id"], retry["run_id"])
        for call, event in [(first, child), (second, retry)]:
            config = call.kwargs["config"]
            self.assertEqual(config["configurable"]["thread_id"], self.design.thread_id)
            self.assertEqual(config["metadata"]["agent_run_id"], event["run_id"])
            self.assertEqual(event["parent_run_id"], root["run_id"])
        self.assertEqual(self.events[-1]["status"], "succeeded")
        self.assertEqual(trace_metadata(), {})
        self.assertIsNone(checkpoint_thread())

    async def test_semantic_review_returns_actionable_feedback_once(self):
        self.agent.model.ainvoke.side_effect = [
            SimpleNamespace(text='{"decision":"revise","feedback":"补充空值提示"}'),
            SimpleNamespace(text='{"decision":"accept"}'),
        ]
        self.docs.ainvoke.side_effect = [product(), product("空值提示必填")]
        result = await self.agent.run(self.design)
        self.assertIn("空值提示必填", result["document_markdown"])
        first, second = self.docs.ainvoke.await_args_list
        self.assertEqual(self.design.instruction, first.args[0]["messages"][0]["content"])
        self.assertIn("补充空值提示", second.args[0]["messages"][0]["content"])
        original, revised = self.agent.model.ainvoke.await_args_list
        self.assertIn("仅支持查询", original.args[0][-1].content)
        self.assertIn("空值提示必填", revised.args[0][-1].content)

    async def test_supervisor_failure_does_not_bypass_review(self):
        self.docs.ainvoke.return_value = product()
        for response in [
            SimpleNamespace(text='{"decision":"accept","agent":"code_agent"}'),
            SimpleNamespace(text='{"decision":"revise"}'),
            RuntimeError("sensitive"),
        ]:
            self.docs.ainvoke.reset_mock()
            self.agent.model.ainvoke.side_effect = [response]
            with self.assertRaises(SupervisionError) as raised:
                await self.agent.run(self.design)
            self.assertNotIn("sensitive", str(raised.exception))
            self.docs.ainvoke.assert_awaited_once()
            self.assertEqual(self.events[-1]["status"], "failed")
            self.assertEqual(trace_metadata(), {})

    async def test_semantic_revision_cannot_loop(self):
        revise = SimpleNamespace(text='{"decision":"revise","feedback":"缺少边界处理"}')
        self.agent.model.ainvoke.side_effect = [revise, revise]
        self.docs.ainvoke.return_value = product()
        with self.assertRaises(DocumentRejected):
            await self.agent.run(self.design)
        self.assertEqual(self.docs.ainvoke.await_count, 2)
        self.assertEqual(self.events[-1]["status"], "failed")

    async def test_wrong_node_then_placeholder_fails_without_third_attempt(self):
        wrong = product()
        wrong["structured_response"]["node_code"] = "technical_solution"
        self.docs.ainvoke.side_effect = [wrong, product("TODO"), product()]
        with self.assertRaisesRegex(DocumentRejected, "需求范围"):
            await self.agent.run(self.design)
        self.assertEqual(self.docs.ainvoke.await_count, 2)
        self.assertEqual(self.events[-1]["status"], "failed")

    async def test_blocked_design_preserves_questions_without_regeneration(self):
        self.docs.ainvoke.return_value = product("阻塞信息：订单号长度是多少？")
        report = await self.agent.run(self.design)
        self.assertEqual(report["status"], "blocked")
        self.agent.model.ainvoke.assert_not_awaited()
        self.assertEqual(report["questions"], ["订单号长度是多少？"])
        self.docs.ainvoke.assert_awaited_once()

    async def test_transport_error_and_cancellation_do_not_retry(self):
        for error, status in [(TimeoutError, "failed"), (asyncio.CancelledError, "cancelled")]:
            self.docs.ainvoke.reset_mock()
            self.docs.ainvoke.side_effect = error
            with self.assertRaises(error):
                await self.agent.run(self.design)
            self.docs.ainvoke.assert_awaited_once()
            self.assertEqual([e["status"] for e in self.events[-2:]], [status, status])
            self.assertEqual(trace_metadata(), {})
            self.assertIsNone(checkpoint_thread())

    async def test_failed_write_followed_by_finish_is_rejected_without_replay(self):
        model = SimpleNamespace(limit=2, next=AsyncMock(side_effect=[
            '{"action":"write","path":"demo","text":"demo"}',
            '{"action":"finish","summary":"已修改"}',
        ]))
        with patch("app.agents.orchestrator_agent.dispatch.CodeModel", return_value=model), \
             patch("app.agents.code_development_agent.tools.SandboxTool.apply",
                   return_value=SimpleNamespace(exit_code=1, stdout="只读")) as write:
            with self.assertRaisesRegex(SandboxError, "文件修改均未成功"):
                await self.agent.run(self.code, runtime=self.runtime)
        write.assert_awaited_once()
        self.runtime.record.assert_awaited_once()
        self.assertEqual(model.next.await_count, 2)
        self.assertEqual(self.events[-1]["agent_code"], "orchestrator_agent")
        self.assertEqual(self.events[-1]["status"], "failed")
        self.assertEqual(trace_metadata(), {})
