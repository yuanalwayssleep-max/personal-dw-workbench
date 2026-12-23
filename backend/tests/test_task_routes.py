"""业务接口统一使用 v1，历史地址不再注册。"""
from unittest import TestCase

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.database import Base
from app.main import create_app


class TaskRoutesTest(TestCase):
    def test_task_routes(self):
        app = create_app()
        client = TestClient(app)
        self.addCleanup(client.close)
        paths = app.openapi()["paths"]
        for prefix in ("/api/v1/env/container/", "/api/v1/sandbox/"):
            self.assertFalse(any(path.startswith(prefix) for path in paths))
        self.assertIn("/api/v1/sandbox-servers", paths)
        self.assertIn("/api/v1/docker/image/list", paths)
        registered = {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
        for method, path in registered:
            if path != "/health":
                self.assertTrue(path.startswith("/api/v1/"), (method, path))
        self.assertTrue({"get", "post"} <= paths["/api/v1/development/tasks"].keys())
        self.assertEqual(client.get("/api/development/tasks").status_code, 404)
        self.assertFalse(any(path.startswith("/api/v1/agent/tasks") for path in paths))
        for method, suffix in (("GET", ""), ("POST", ""), ("GET", "/abc"), ("POST", "/abc/cancel"),
                               ("POST", "/abc/release"), ("GET", "/abc/runs/1/patch"),
                               ("GET", "/abc/runs/1/logs"), ("GET", "/abc/runs/1/files/a/diff")):
            self.assertEqual(client.request(method, "/api/v1/agent/tasks" + suffix).status_code, 404)
        for method, suffix in (
            ("POST", "/env/container/create"), ("GET", "/sandbox/images"),
            ("GET", "/env/{envId}/db-connections/{id}"), ("POST", "/setting/prompt/"),
            ("GET", "/dev-sub-stage/list"), ("GET", "/dev-sub-stage/document"),
            ("POST", "/dev-sub-stage/submit"), ("POST", "/dev-sub-stage/generate"),
            ("GET", "/sandbox-servers/{record_id}"), ("GET", "/projects/{project_id}"),
        ):
            self.assertNotIn((method, "/api/v1" + suffix), registered)
        for prefix in ("/api", "/api/v1"):
            legacy = prefix + "/code-dev/tasks"
            self.assertFalse(any(path.startswith(legacy) for path in paths))
            for method, suffix in (
                ("POST", ""), ("POST", "/1/retry"), ("GET", ""), ("GET", "/1"),
                ("GET", "/1/files/2/diff"), ("GET", "/1/patch"), ("GET", "/1/logs?stage=build"),
            ):
                with self.subTest(method=method, url=legacy + suffix):
                    self.assertEqual(client.request(method, legacy + suffix).status_code, 404)

    def test_orm_does_not_recreate_retired_tables(self):
        self.assertEqual({name for name in Base.metadata.tables if name.startswith(("t_env_sandbox", "t_env_container_"))},
                         {"t_env_sandbox", "t_env_sandbox_service"})
        self.assertNotIn("sandbox_instance_id", Base.metadata.tables["t_project_workspace"].c)
        self.assertTrue({"t_dev_code_task", "t_dev_code_task_file"}.isdisjoint(Base.metadata.tables))
