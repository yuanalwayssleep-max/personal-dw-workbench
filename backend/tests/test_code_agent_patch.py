"""在临时 Git 仓库验证累积补丁，不需要 Docker、模型或远程仓库。"""
import asyncio
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from pydantic import SecretStr
from app.modules.agent_tasks.runner import Runner
from app.infrastructure.docker.client import CommandResult
from app.core.config import settings
from app.modules.agent_tasks.schemas import TaskRequest


class GitFixture:
    def __init__(self, root):
        self.root = root

    async def exec(self, argv, *, env=None, on_bytes=None):
        assert argv[0] == 'git'
        result = await asyncio.to_thread(subprocess.run, argv, cwd=self.root, capture_output=True, check=False,
                                         env=env, timeout=15)
        if on_bytes:
            on_bytes(result.stdout)
        return CommandResult(result.returncode, result.stdout.decode(errors='replace') if not on_bytes else '',
                             result.stderr.decode(errors='replace'))


class PatchTest(IsolatedAsyncioTestCase):
    async def test_cumulative_patch_applies_from_original_checkout(self):
        self.enterContext(patch.multiple(settings, github_access_token=None,
                                         deepseek_api_key=SecretStr("test-credential-for-patch")))
        payload = TaskRequest(repo_url="https://example.com/test", requirement="测试补丁")
        root = Path(self.enterContext(TemporaryDirectory()))
        self.box = GitFixture(root)

        def git(*args, data=None):
            subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=test',
                            '-c', 'user.email=test@example.com', *args], cwd=root,
                           capture_output=True, check=True, input=data, timeout=15)

        git('init', '-q', '-b', 'main')
        (root / 'edit.txt').write_text('old')
        (root / 'removed.txt').write_text('remove')
        git('add', '.')
        git('commit', '-qm', 'initial')
        (root / 'edit.txt').write_text('modified')
        (root / 'removed.txt').unlink()
        (root / '新 文件.bin').write_bytes(b'\0\xffabc')
        first = Runner(self.box, payload, AsyncMock())
        first.ready = True
        changes = await first.changes()
        self.assertEqual(first.actual_branch, "main")
        self.assertEqual({item["change_type"] for item in changes}, {"added", "modified", "deleted"})
        self.assertIn(b"GIT binary patch", first.patch)
        git('add', '-A')
        git('commit', '-qm', 'round1')
        (root / 'large.txt').write_text('X' * 9000)
        second = Runner(self.box, payload, AsyncMock(), base_commit=first.base_commit)
        second.ready = True
        changes = await second.changes()
        self.assertEqual(len(changes), 4)
        preview = next(change for change in changes if change["file_path"] == "large.txt")
        self.assertTrue(preview["truncated"])
        self.assertEqual(len(preview["diff"]), 4000)
        git('checkout', '-q', '--detach', first.base_commit, '--force')
        git('apply', '--check', '-', data=second.patch)
        git('apply', '-', data=second.patch)
        self.assertFalse((root / 'removed.txt').exists())
        self.assertEqual((root / 'edit.txt').read_text(), 'modified')
        self.assertEqual((root / '新 文件.bin').read_bytes(), b'\0\xffabc')
        self.assertEqual((root / 'large.txt').read_text(), 'X' * 9000)
        (root / 'secret.bin').write_bytes(b'\0test-credential-for-patch')
        changes = await second.changes()
        self.assertIsNone(second.patch)
        self.assertIn("敏感", second.patch_error)
        self.assertNotIn("test-credential-for-patch", str(changes))
