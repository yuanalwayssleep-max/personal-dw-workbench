"""主 Agent 是唯一运行入口。检查生产依赖和运行时拒绝行为。"""
import ast
import asyncio
from importlib.util import resolve_name
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app.agent_engine import AgentNode
from app.agent_engine.sandbox import CommandResult, SandboxError
from app.agent_engine.context import require_child, supervised_child, supervision, trace_metadata
from app.agent_engine.telemetry import bind_recorder, source
from app.agent_engine.telemetry.context import agent_run
from app.agents.chat_agent import create_chat_agent
from app.agents.chat_agent.attachments import AttachmentContext, answer_attachments
from app.agents.code_development_agent.agent import CodeModel, develop
from app.agents.code_development_agent.chat_node import advice_node, code_node
from app.agents.code_development_agent.tools import SandboxTool
from app.agents.orchestrator_agent import AgentClient, Conversation, WorkspaceSetup, build_orchestrator
from app.agents.requirement_analysis_agent import create_requirement_agent
from app.agents.requirement_analysis_agent.agent import generate_requirement_document
from app.core.config import settings
from tests.test_requirement_generation import DocumentModel


class DispatchBoundaryTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.enterContext(bind_recorder("17", self.events.append))
        self.enterContext(source("data_qa", 1))
        self.saver = InMemorySaver()
        self.chat = create_chat_agent(FakeListChatModel(responses=["禁止调用"]), checkpointer=self.saver)
        self.model = DocumentModel()
        self.docs = create_requirement_agent(model=self.model, checkpointer=self.saver)
        self.state = {"question": "问题", "conversation_id": 1, "history": [], "user_id": "17"}

    async def test_tracking_and_thread_id_cannot_authorize_execution(self):
        agent = build_orchestrator(self.chat, self.docs, checkpointer=self.saver)
        box, model, tasks, journal = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
        config = {"configurable": {"thread_id": "known"}}
        attempts = [
            lambda: agent.questions.ainvoke(self.state, config),
            lambda: self.chat.ainvoke({}, config),
            lambda: self.docs.ainvoke({}, config),
            lambda: generate_requirement_document(self.docs, "正文", node_code="product_design"),
            lambda: answer_attachments(model, self.state, AttachmentContext()),
            lambda: advice_node(model).reply(self.state),
            lambda: code_node(tasks).reply(dict(self.state, question="/code_agent get demo")),
            lambda: CodeModel(settings).next([]),
            lambda: develop(box, model, "写代码", str, AsyncMock(), journal=journal),
            lambda: SandboxTool(box).apply({"action": "write", "path": "x"}),
        ]
        with supervision("known"):
            with self.assertRaises(RuntimeError), supervised_child("chat_agent", action="conversation:general"):
                self.fail("只有执行追踪时禁止派发")
            for attempt in attempts:
                with self.subTest(line=attempt.__code__.co_firstlineno), self.assertRaisesRegex(RuntimeError, "调度授权"):
                    await attempt()
        self.assertEqual(self.model.calls, 0)
        for resource in (box, model, tasks, journal):
            self.assertFalse(resource.mock_calls)
        self.assertFalse(list(self.saver.list(None)))
        self.assertFalse(any(event["parent_run_id"] for event in self.events))

    async def test_child_cannot_reenter_parent_or_use_other_actions(self):
        released = asyncio.Event()

        async def delayed():
            await released.wait()
            require_child("conversation:probe")

        async def probe(state):
            require_child("conversation:probe")
            with self.assertRaisesRegex(RuntimeError, "子 Agent"):
                await parent.run(Conversation(state))
            with self.assertRaises(RuntimeError):
                await self.chat.ainvoke({})
            with self.assertRaises(RuntimeError):
                await develop(None, None, "越权", str, AsyncMock())
            self.pending = asyncio.create_task(delayed())
            return "完成"

        parent = build_orchestrator(self.chat, self.docs, extra_nodes=[AgentNode("probe", lambda _: True, probe)])
        self.assertEqual((await parent.run(Conversation(self.state)))["answer"], "完成")
        released.set()
        with self.assertRaisesRegex(RuntimeError, "调度授权"):
            await self.pending
        root, child = [e for e in self.events if e["status"] == "running"]
        self.assertEqual(child["parent_run_id"], root["run_id"])
        self.assertEqual(trace_metadata(), {})

    def test_orphan_and_mismatched_child_records_are_rejected(self):
        with self.assertRaises(RuntimeError), agent_run("chat_agent"):
            self.fail("禁止孤立子执行")
        with supervision(), self.assertRaises(RuntimeError), agent_run("chat_agent", parent="invalid"):
            self.fail("禁止冒用其他主执行")
        self.assertFalse(any(event["parent_run_id"] for event in self.events))


# 业务只复用纯模板和附件数据。新增执行能力须在主 Agent 内接入。
PUBLIC = {
    "chat_agent.attachments.AttachmentContext",
    "requirement_analysis_agent.nodes.NODE_CODES",
}
STARTUP = {"chat_agent.create_chat_agent", "code_development_agent.chat_node.code_node",
           "requirement_analysis_agent.create_requirement_agent", "requirement_analysis_agent.CHECKPOINT_TYPES"}
PARENT = "app.agents.orchestrator_agent"


def allowed(module, target):
    if module.startswith(("app.agents.", "app.agent_engine.")):
        for dependency in ("app.modules", "app.core", "app.infrastructure", "app.workflow", "langgraph.checkpoint.postgres",
                           "fastapi", "sqlalchemy", "psycopg", "sqlite3", "asyncssh"):
            if target == dependency or target.startswith(dependency + "."):
                return False
    if target.startswith("app.agent_engine.context._") or target in {
        "app.agent_engine.context", "app.agent_engine.context.*", "app.agent_engine.context.supervised_child",
    }:
        return module == PARENT + ".dispatch" and target.rsplit(".", 1)[-1] in {"_dispatching", "supervised_child"}
    if target in {"app.agent_engine.telemetry.context", "app.agent_engine.telemetry.context.*",
                  "app.agent_engine.telemetry.context.agent_run", "app.agent_engine.context.agent_run"}:
        return module == "app.agent_engine.context"
    if target.startswith("app.agent_engine.engine.") or target == "app.agent_engine.engine":
        return module.startswith("app.agents.")
    if not target.startswith("app.agents."):
        return target != "app.agents"
    path = target.removeprefix("app.agents.")
    package = path.partition(".")[0]
    if module.startswith(PARENT + "."):
        return True
    if module.startswith("app.agents." + package + "."):
        return True
    if package == "orchestrator_agent":
        if path == "orchestrator_agent.build_orchestrator":
            return module == "app.core.lifespan"
        return path.partition(".")[2] in {
            "Orchestrator", "Conversation", "DesignTask", "CodingTask", "CodeRuntime", "ReleaseTask", "ReleaseRuntime", "SupervisionError",
            "DocumentRejected", "ChatState", "conversation",
        }
    if module == "app.core.lifespan" and path in STARTUP:
        return True
    return path in PUBLIC or path.startswith("requirement_analysis_agent.templates.")


class AgentDependenciesTest(TestCase):
    def test_forbidden_dependencies(self):
        for target in ("app.agents.release_agent.agent.execute", "app.agents.chat_agent", "app.agents.code_development_agent.agent.develop",
                       "app.agents.requirement_analysis_agent.create_requirement_agent",
                       "app.agents.orchestrator_agent.dispatch.delegate", "app.agent_engine.context._dispatching",
                       "app.agent_engine.context.supervised_child", "app.agent_engine.telemetry.context.agent_run"):
            self.assertFalse(allowed("app.modules.workbench.node_execution", target), target)
        self.assertFalse(allowed("app.agents.chat_agent.agent", "app.agents.code_development_agent.chat_node"))
        for caller in ("app.modules.agent_tasks.runner", "app.modules.workbench.executor"):
            self.assertFalse(allowed(caller, "app.agents.code_development_agent.agent.develop"))
        for dependency in ("app.modules.agent_tasks.schemas.TaskRequest", "app.core.database.engine",
                           "sqlalchemy.orm.Session", "psycopg", "fastapi.HTTPException"):
            self.assertFalse(allowed("app.agents.code_development_agent.chat_node", dependency))

    def test_production_imports(self):
        root = Path(__file__).resolve().parents[1]
        violations = []
        for path in (root / "app").rglob("*.py"):
            file = path.relative_to(root)
            module = ".".join(file.with_suffix("").parts)
            package = module.rpartition(".")[0]
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    base = resolve_name("." * node.level + (node.module or ""), package) + "."
                elif isinstance(node, ast.Import):
                    base = ""
                else:
                    continue
                for alias in node.names:
                    target = base + alias.name
                    sdk = module.startswith(("app.agents.", "app.agent_engine."))
                    absolute = not getattr(node, "level", 0)
                    if not allowed(module, target) or (sdk and absolute and target.split(".")[0] == "app"):
                        violations.append(f"{file}:{node.lineno} -> {target}")
        self.assertEqual(violations, [], "禁止绕过主 Agent，检查下列依赖")


class SDKTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.box = AsyncMock()
        self.box.exec.return_value = CommandResult(0, "", "")
        self.factory = Mock(return_value=self.box)
        self.auth = AsyncMock(return_value=True)
        self.save, self.record = AsyncMock(), AsyncMock()
        self.events = []
        self.saver = InMemorySaver()
        self.model = FakeListChatModel(responses=[
            '{"action":"write","path":"sample.txt","text":"hello"}',
            '{"action":"finish","summary":"已保存"}',
        ])
        self.client = AgentClient(namespace="demo", model=self.model, authorize=self.auth,
                                  checkpointer=self.saver, recorder=self.events.append, workspace=self.factory)

    async def code(self):
        return await self.client.code("u", "task", "创建示例", save=self.save, record=self.record,
                                      setup=WorkspaceSetup(("npm", "ci"), python_venv=True))

    async def test_denied_before_acquire(self):
        self.auth.return_value = False
        with self.assertRaises(PermissionError):
            await self.code()
        self.factory.assert_not_called()
        self.assertFalse(self.events)
        self.assertFalse(list(self.saver.list(None)))

    async def test_code_and_cleanup(self):
        self.assertEqual(await self.code(), ("已保存", True))
        self.auth.assert_awaited_once_with("u", "coding", "task")
        self.box.create.assert_awaited_once()
        argv = [c.args[0] for c in self.box.exec.await_args_list]
        self.assertEqual(argv[:2], [["python3", "-m", "venv", "../venv"], ["npm", "ci"]])
        self.assertEqual(argv[2][:3], ["python3", "-I", "-c"])
        self.save.assert_awaited_once_with(self.box, "已保存", True)
        self.box.destroy.assert_awaited_once()
        self.box.close.assert_awaited_once()
        self.assertTrue(list(self.saver.list(None)))
        root, child = [e for e in self.events if e["status"] == "running"]
        self.assertEqual(child["parent_run_id"], root["run_id"])

    async def test_workspace_check_is_fixed_cached_and_not_an_edit(self):
        self.model.responses = ['{"action":"check_workspace"}'] * 2 + ['{"action":"finish","summary":"检查完成"}']
        self.box.exec.return_value = CommandResult(0, "ok", "private")
        self.assertEqual(await self.code(), ("检查完成", False))
        self.assertEqual(self.box.exec.await_count, 3)
        self.assertEqual(self.box.exec.await_args.args[0][:-1], ["python3", "-I", "-B", "-S", "-c"])

    async def test_workspace_check_rejects_arguments_and_invalid_output(self):
        self.model.responses = ['{"action":"check_workspace","path":"fake"}']
        with self.assertRaisesRegex(SandboxError, "不接受额外参数"):
            await self.code()
        self.assertEqual(self.box.exec.await_count, 2)
        self.model.responses = ['{"action":"check_workspace"}']
        self.box.exec.return_value = CommandResult(0, "private", "")
        with self.assertRaisesRegex(SandboxError, "工作区检查失败"):
            await self.code()

    async def test_sdk_injects_only_configured_unit_command(self):
        self.model.responses.insert(1, '{"action":"run_tests"}')
        await self.client.code("u", "task", "修改并自测", save=self.save, record=self.record,
                               setup=WorkspaceSetup(unit=("python3", "-m", "unittest")))
        self.box.exec.assert_awaited_with(["python3", "-m", "unittest"])
        self.record.assert_any_await("run_tests", "", 0, "")
        self.box.destroy.assert_awaited_once()

    async def test_save_failed_keeps_workspace(self):
        self.save.side_effect = OSError()
        with self.assertRaises(OSError):
            await self.code()
        self.box.destroy.assert_not_awaited()
        self.box.close.assert_awaited_once()

    async def test_invalid_model_action_and_cancel(self):
        self.model.responses = ['{"action":"exec","path":"x"}']
        with self.assertRaises(SandboxError):
            await self.code()
        self.assertEqual(self.box.exec.await_count, 2)
        self.box.exec.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.code()
        self.save.assert_not_awaited()
        self.box.interrupt.assert_awaited_once()
        self.assertEqual(self.box.destroy.await_count, 2)
        self.assertEqual(self.box.close.await_count, 2)

    async def test_chat_thread_isolation(self):
        self.model.responses = ['{"plan":[{"role":"general","task":"问候"}],"deliver":[]}',
                                "你好呀", '{"plan":[],"deliver":[1]}']
        for uid in ("one", "two"):
            self.assertEqual(await self.client.chat(uid, 1, "你好"), "你好呀")
        threads = {item.config["configurable"]["thread_id"] for item in self.saver.list(None)}
        self.assertEqual(len(threads), 2)
        self.factory.assert_not_called()

    async def test_design_with_host_model(self):
        class ReviewedModel(DocumentModel):
            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                if "需求设计主管" in messages[0].content:
                    return FakeListChatModel(responses=['{"decision":"accept"}'])._generate(messages)
                return super()._generate(messages, **kwargs)

        client = AgentClient(namespace="demo", model=ReviewedModel(), authorize=self.auth)
        for node in ("product", "technical", "acceptance"):
            result = await client.design("u", "task", node, "生成设计文档")
            self.assertEqual(result["status"], "completed")
            self.auth.assert_awaited_with("u", "design:" + node, "task")
