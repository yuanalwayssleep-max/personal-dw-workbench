"""验证 Git 子进程凭据隔离、临时文件清理和异常脱敏。"""
from pathlib import Path
import subprocess
from unittest import TestCase
from unittest.mock import patch

from app.infrastructure.git.client import GitError, git_capture, git_credentials


class GitClientTest(TestCase):
    def test_askpass_is_scoped_to_git(self):
        token = "temporary-test-token"
        with patch.dict("os.environ", {"DATABASE_URL": "private", "CODEX_API_KEY": "private"}):
            with git_credentials(token) as env:
                self.assertNotIn("DATABASE_URL", env)
                self.assertNotIn("CODEX_API_KEY", env)
                script = Path(env["GIT_ASKPASS"])
                self.assertNotIn(token, script.read_text())
                for prompt, expected in (("Username", "x-access-token"), ("Password", token)):
                    output = subprocess.check_output([script, prompt], env=env, text=True)
                    self.assertEqual(output.strip(), expected)
        self.assertFalse(script.exists())
        with git_credentials("") as env:
            self.assertNotIn("GIT_ASKPASS", env)

    def test_git_failure_does_not_expose_diagnostics(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, stderr=b"private")):
            with self.assertRaises(GitError) as error:
                git_capture(["status"], Path.cwd())
        self.assertNotIn("private", str(error.exception))
