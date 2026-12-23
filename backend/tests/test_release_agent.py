"""使用命令替身验证回归与发布权限、版本和执行追踪。"""
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from app.agent_engine.context import checkpoint_thread, supervision, trace_metadata
from app.agent_engine.telemetry import bind_recorder, source
from app.agents.orchestrator_agent import Orchestrator, ReleaseRuntime, ReleaseTask
from app.agents.release_agent.agent import execute
from app.core.config import ProjectCommands
from app.infrastructure.docker.client import CommandResult, SandboxError


class ReleaseTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = Orchestrator()
        commands = ProjectCommands(repo_id=7, target="stage", regression=["regress"],
                                   deploy=["publish"], health=["probe"])
        self.box = Mock(exec=AsyncMock(return_value=CommandResult(0, "", "")))
        self.tree = AsyncMock(return_value="v1")
        self.runtime = ReleaseRuntime(self.box, commands, str, AsyncMock(), read_tree=self.tree)
        self.deploy = ReleaseTask("workbench", "deploy", commit="a" * 40, tree="v1", unit_tree="v1",
                                  tested_tree="v1", repo_id=7, target="stage", confirmed=True)

    async def test_only_authorized_dispatch_can_publish(self):
        with self.assertRaises(RuntimeError):
            await execute(self.deploy, self.runtime)
        for task in (replace(self.deploy, entry="agent_task"), replace(self.deploy, confirmed=False)):
            with self.assertRaises(SandboxError):
                await self.agent.run(task, runtime=self.runtime)
        for task in (replace(self.deploy, action="unknown"), replace(self.deploy, entry="chat")):
            with self.assertRaises(ValueError):
                await self.agent.run(task, runtime=self.runtime)
        self.tree.assert_not_awaited()
        self.box.exec.assert_not_awaited()

    async def test_version_and_project_must_match(self):
        for task in (replace(self.deploy, tested_tree=None), replace(self.deploy, tested_tree="v0"),
                     replace(self.deploy, repo_id=8), replace(self.deploy, unit_tree="v0")):
            with self.assertRaises(SandboxError):
                await self.agent.run(task, runtime=self.runtime)
        self.box.exec.assert_not_awaited()

    async def test_regression_must_not_change_workbench_tree(self):
        self.tree.side_effect = ["v1", "v2"]
        with self.assertRaisesRegex(SandboxError, "改变了代码"):
            await self.agent.run(replace(self.deploy, action="regression"), runtime=self.runtime)
        self.box.exec.assert_awaited_once_with(["regress"])

    async def test_deployment_failure_stops_before_health_and_settles_once(self):
        events = []
        self.box.exec.return_value = CommandResult(1, "", "failed")
        with bind_recorder("alice", events.append), source("workbench", "42"), self.assertRaises(SandboxError):
            await self.agent.run(self.deploy, runtime=self.runtime)
        self.box.exec.assert_awaited_once_with(["publish"])
        self.assertEqual([(e["agent_code"], e["status"]) for e in events[-2:]],
                         [("release_agent", "failed"), ("orchestrator_agent", "failed")])
        self.assertEqual(trace_metadata(), {})

    async def test_task_inherits_trace_and_thread_without_model_or_release_evidence(self):
        events = []

        async def regression(argv):
            self.assertEqual(checkpoint_thread(), "qa:1")
            self.assertEqual(trace_metadata()["agent_run_id"], events[-1]["run_id"])
            return CommandResult(0, "", "")

        self.box.exec.side_effect = regression
        with bind_recorder("alice", events.append), source("agent_task", "42", turn_id=123), supervision("qa:1"):
            result = await self.agent.run(ReleaseTask("agent_task", "regression"), runtime=self.runtime)
        self.assertIsNone(result.tested_tree)
        self.box.exec.assert_awaited_once_with(["regress"])
        root, child, completed, end = events
        self.assertEqual(child["agent_code"], "release_agent")
        self.assertEqual(child["parent_run_id"], root["run_id"])
        self.assertEqual(child["turn_id"], 123)
        self.assertEqual((completed["status"], end["status"]), ("succeeded", "succeeded"))
        self.assertIsNone(checkpoint_thread())
