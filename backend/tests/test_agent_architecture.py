"""使用实际编译的问答图，模型、任务服务及登录身份使用测试替身。"""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agent_engine import AgentNode
from app.agents.code_development_agent.chat_node import code_node
from app.agents.orchestrator_agent import Conversation, build_orchestrator
from app.core.database import get_db
from app.main import create_app
from app.modules.auth.access import Access


class ArchitectureTest(IsolatedAsyncioTestCase):
    def build(self, *extra):
        return build_orchestrator(Mock(), Mock(), model=FakeListChatModel(responses=["private-model-response"]),
                                  extra_nodes=[code_node(Mock()), *extra])

    def test_conversation_and_controlled_tasks_are_grouped_by_agent(self):
        snapshot = self.build().architecture
        agents = {n.id for n in snapshot.nodes if n.type != "capability"}
        self.assertEqual(agents, {"orchestrator_agent", "chat_agent", "requirement_analysis_agent",
                                  "code_development_agent", "release_agent"})
        nodes = {n.id: n for n in snapshot.nodes}
        parents = {e.target: e.source for e in snapshot.edges}
        self.assertEqual(len(snapshot.edges), len(nodes) - 1)
        self.assertEqual(set(parents), set(nodes) - {"orchestrator_agent"})
        for child in agents - {"orchestrator_agent"}:
            self.assertEqual(parents[child], "orchestrator_agent")
        for stage in ("chat_answer", "attachment_answer"):
            self.assertEqual(parents["stage:" + stage], "chat_agent")
        for stage in ("product_design", "technical_solution", "acceptance_criteria"):
            self.assertEqual(parents["stage:" + stage], "requirement_analysis_agent")
            self.assertIn("开发任务管理", nodes["stage:" + stage].scenarios)
        self.assertEqual(parents["stage:code_advice"], "code_development_agent")
        self.assertEqual(parents["stage:code_development"], "code_development_agent")
        self.assertEqual(parents["stage:regression"], "release_agent")
        self.assertEqual(parents["stage:deploy"], "release_agent")
        self.assertIn("独立代码任务", nodes["stage:regression"].scenarios)
        self.assertEqual(nodes["stage:deploy"].scenarios, ("开发任务管理",))
        self.assertFalse(nodes["stage:code_advice"].tools)
        self.assertIn("写入文件", nodes["stage:code_development"].tools)
        self.assertIn("规划与复核 → 代码咨询", nodes["orchestrator_agent"].routes)

    def test_rebuild_adds_and_removes_extension_without_running_it(self):
        run = AsyncMock(return_value="private-reply")
        extension = AgentNode("example", lambda _: False, run, display_name="示例助手",
                              description="说明", tools=("查询",))
        first, second = self.build(extension).architecture, self.build().architecture
        self.assertEqual(len(first.nodes), len(second.nodes) + 1)
        self.assertEqual(len(first.edges), len(second.edges) + 1)
        item = next(n for n in first.nodes if n.id == "example")
        self.assertEqual((item.name, item.description, item.tools), ("示例助手", "说明", ("查询",)))
        self.assertIn("示例助手 → 结束", item.routes)
        self.assertNotIn("example", {n.id for n in second.nodes})
        run.assert_not_called()

    async def test_snapshot_failure_does_not_block_dispatch(self):
        node = AgentNode("example", lambda _: True, AsyncMock(return_value="正常回复"))
        with patch.object(CompiledStateGraph, "get_graph", side_effect=ValueError("private-error")), \
             self.assertLogs("uvicorn.error.workbench", "WARNING") as logs:
            agent = self.build(node)
        self.assertIsNone(agent.architecture)
        self.assertNotIn("private-error", str(logs.output))
        result = await agent.run(Conversation({"conversation_id": 1, "history": [], "question": "测试"}))
        self.assertEqual(result["answer"], "正常回复")

    def test_read_only_api_and_permissions(self):
        app = create_app()
        app.dependency_overrides[get_db] = lambda: Mock(info={})
        client = TestClient(app)
        self.addCleanup(client.close)
        path = "/api/v1/agents/architecture"
        self.assertEqual(client.get(path).status_code, 401)
        with patch("app.modules.auth.service.authenticate", return_value=Mock(id=7)), \
             patch("app.modules.auth.access.resolve", return_value=Access((), frozenset())) as access:
            self.assertEqual(client.get(path).status_code, 403)
            access.return_value = Access((), frozenset({"model_log.read"}))
            app.state.orchestrator_agent = self.build()
            with patch.object(CompiledStateGraph, "get_graph", side_effect=AssertionError("不应按请求生成")):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.json(), client.get(path).json())
            self.assertNotIn("private-model-response", response.text)
            data = response.json()["data"]
            self.assertEqual(set(data), {"nodes", "edges", "generated_at"})
            for item in data["nodes"]:
                self.assertEqual(set(item), {"id", "name", "type", "description", "scenarios", "tools", "routes"})
            app.state.orchestrator_agent = self.build(AgentNode("added", lambda _: False, AsyncMock()))
            self.assertIn("added", {n["id"] for n in client.get(path).json()["data"]["nodes"]})
            app.state.orchestrator_agent = self.build()
            self.assertEqual(len(client.get(path).json()["data"]["nodes"]), len(data["nodes"]))
            with patch.object(CompiledStateGraph, "get_graph", side_effect=RuntimeError), \
                 self.assertLogs("uvicorn.error.workbench", "WARNING"):
                app.state.orchestrator_agent = self.build()
            self.assertEqual(client.get(path).status_code, 503)
