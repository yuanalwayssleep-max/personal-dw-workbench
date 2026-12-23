"""外部适配器仅依赖自身声明的输入协议，业务侧提供满足协议的对象。"""
import ast
from pathlib import Path
from typing import get_type_hints
from unittest import TestCase

from app.infrastructure.database.probe import ProbeTarget, probe
from app.infrastructure.ssh.client import PasswordTarget, check_password


class InfrastructureDependenciesTest(TestCase):
    def test_type_annotations_resolve_without_business_imports(self):
        for fn, param, protocol in [(check_password, 'target', PasswordTarget), (probe, 'body', ProbeTarget)]:
            self.assertIs(get_type_hints(fn)[param], protocol)

    def test_no_imports_from_business_packages(self):
        root = Path(__file__).resolve().parents[1] / 'app' / 'infrastructure'
        for path in root.rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.ImportFrom):
                    names = [f'{node.module}.{alias.name}' for alias in node.names]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                else:
                    continue
                for name in names:
                    self.assertFalse(name.startswith(('app.modules.', 'app.agents.')), f'{path.name} 引用了 {name}')
