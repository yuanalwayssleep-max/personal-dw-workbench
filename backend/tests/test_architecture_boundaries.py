"""只解析源码。动态 SQL、线程阻塞和恢复语义仍由场景测试验证。"""
import ast
import re
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
DDL = re.compile(
    r"(?:^|;)\s*(?:create(?:\s+or\s+replace)?(?:\s+unique)?|alter|drop)\s+"
    r"(?:table|index|schema|view|sequence|trigger|function|materialized\s+view)\b", re.I,
)
SQL_CALLS = {"execute", "executemany", "executescript", "exec_driver_sql"}


def sql_literal(expr: ast.expr) -> str:
    """识别常见 SQL 包装和格式化字符串的固定部分。"""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value
    if isinstance(expr, ast.JoinedStr):
        return "".join(sql_literal(value) if isinstance(value, ast.Constant) else "?" for value in expr.values)
    if isinstance(expr, ast.Call):
        if isinstance(expr.func, ast.Attribute) and expr.func.attr == "format":
            return sql_literal(expr.func.value)
        if expr.args and ast.unparse(expr.func).split(".")[-1] in {"SQL", "text"}:
            return sql_literal(expr.args[0])
    return ""


def violations(path: Path, source: str) -> list[str]:
    repository = path.stem == "repository" or path.stem.endswith("_repository") or "repositories" in path.parts
    deployment = path == Path("app/core/deployment.py")
    migration = deployment or path == Path("app/core/schema.py")
    issues = []
    for node in ast.walk(ast.parse(source, filename=str(path))):
        reason = None
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.level:
                continue
            prefix = node.module + "." if isinstance(node, ast.ImportFrom) else ""
            names = [prefix + item.name for item in node.names]
            if not deployment and any(name in {"app.core.schema.initialize_schema", "app.core.checkpoint_schema.prepare_checkpoints",
                                                  "app.modules.auth.service.bootstrap", "app.core.deployment"}
                                        or name.startswith("app.core.deployment.") for name in names):
                reason = "应用导入部署入口"
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if repository and name == "commit":
                reason = "仓储自行提交事务"
            elif not migration and name in {"create_all", "drop_all", "initialize_schema"}:
                reason = "运行时调用结构升级"
            elif not migration and name in SQL_CALLS and node.args and DDL.search(sql_literal(node.args[0])):
                reason = "运行时执行 DDL"
        if reason:
            issues.append(f"{path}:{node.lineno} {reason}")
    return issues


class ArchitectureBoundariesTest(TestCase):
    def test_application(self):
        issues = []
        for path in sorted((ROOT / "app").rglob("*.py")):
            issues.extend(violations(path.relative_to(ROOT), path.read_text(encoding="utf-8")))
        self.assertFalse(issues, "\n".join(issues))

    def test_rejects_boundary_crossings(self):
        for source in (
            "import app.core.deployment as deploy",
            "from app.core.schema import initialize_schema as init",
            "from app.core.deployment import initialize_workbench",
            "from app.core.checkpoint_schema import prepare_checkpoints",
            "from app.modules.auth.service import bootstrap",
            "Base.metadata.create_all(bind=engine)",
            "schema.initialize_schema()",
            "db.execute(text('ALTER TABLE t ADD COLUMN x int'))",
            "db.execute(sql.SQL('CREATE SCHEMA {}').format(name))",
            "db.executescript('SELECT 1; DROP TABLE t')",
            "db.exec_driver_sql(f'CREATE UNIQUE INDEX {name} ON t(id)')",
            "session.commit()",
        ):
            with self.subTest(source=source):
                self.assertTrue(violations(Path("app/modules/demo/item_repository.py"), source))

    def test_allows_normal_operations(self):
        for path, source in (
            ("app/modules/demo/repository.py", "db.flush(); db.execute('SELECT * FROM t')"),
            ("app/modules/demo/service.py", "db.commit()"),
            ("app/core/schema.py", "Base.metadata.create_all(bind=connection)"),
            ("app/core/lifespan.py", "from app.core.schema import check_schema"),
            ("app/modules/demo/service.py", "example = 'CREATE TABLE t(id int)'"),
        ):
            with self.subTest(path=path):
                self.assertEqual(violations(Path(path), source), [])
