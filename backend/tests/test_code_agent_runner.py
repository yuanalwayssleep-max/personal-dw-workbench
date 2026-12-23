"""自研模型协议、密钥边界、文件工具与补丁契约测试。"""
import json
import httpx
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock

from pydantic import SecretStr

from app.modules.agent_tasks.runner import Runner
from app.agents.orchestrator_agent import CodeRuntime, CodingTask, Orchestrator
from app.agents.code_development_agent.agent import CodeModel
from app.core.credentials import cleaner
from app.agents.code_development_agent.tools import FILE_TOOL
from app.infrastructure.docker.client import CommandResult, SandboxError
from app.core.config import settings, ProjectCommands
from app.modules.agent_tasks.schemas import TaskRequest


async def run_code(box, config, instruction, *secrets):
    runtime = CodeRuntime(box, config, cleaner(*secrets), AsyncMock())
    return await Orchestrator().run(CodingTask("agent_task", instruction), runtime=runtime)


class FakeBox:
    def __init__(self):
        self.binding = SimpleNamespace(commands=ProjectCommands())
        self.calls = []
        self.results = {}
        self.raw = b""

    async def exec(self, argv, *, env=None, cwd="/workspace/repo", on_line=None, on_bytes=None, timeout=None):
        if argv[0] == 'git':
            kind = next(arg for arg in argv if arg in ("clone", "add", "rev-parse", "diff"))
        else:
            kind = argv[-1]
        self.calls.append((kind, argv, env or {}, cwd))
        if kind == "rev-parse":
            return CommandResult(0, "a" * 40 + "\nmain\n", "")
        if on_bytes and "--raw" in argv:
            on_bytes(self.raw)
        return self.results.get(kind, CommandResult(0, "", ""))


class RunnerTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.multiple(settings, github_access_token=SecretStr("github-credential"),
                                         deepseek_base_url="https://api.example.org",
                                         deepseek_model="deepseek-flash", deepseek_api_key=SecretStr("api-credential")))
        self.actions = ['{"action":"write","path":"a.py","text":"pass"}', '{"action":"finish","summary":"完成"}']
        self.next = self.enterContext(patch.object(CodeModel, 'next', side_effect=self.actions))
        self.checkout = self.enterContext(patch("app.modules.agent_tasks.runner.checkout"))
        self.box = FakeBox()
        self.emitted = []

    async def emit(self, kind, value):
        self.emitted.append((kind, value))

    def runner(self, url="https://github.com/org/example.git", **values):
        payload = TaskRequest(repo_url=url, requirement="修改 $(cat a)\n'文件'" + "X" * 90000,
                              sandbox={},
                              **values)
        return Runner(self.box, payload, self.emit)

    async def test_credential_scoping_and_test_order(self):
        runner = self.runner(branch="main")
        result = await runner.run(False, orchestrator=Orchestrator())
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["deploy_result"]["status"], "skipped")
        revision, edit, unit, regression = self.box.calls
        self.checkout.assert_awaited_once_with(self.box, runner.payload.repo_url, "main", "")
        self.assertNotIn("api-credential", str(self.box.calls))
        self.assertNotIn("github-credential", str(self.box.calls))
        self.assertNotIn('$(cat a)', str(self.box.calls))
        self.assertEqual((unit[0], regression[0]), ('tests/unit', 'tests/regression'))
        self.assertNotIn("credential", str(self.emitted))

    async def test_sandbox_feedback_repair_and_budget(self):
        box = AsyncMock()
        ok = CommandResult(0, "", "")
        box.exec.side_effect = [ok, CommandResult(1, "", "broken api-credential"), ok, ok, ok]
        record = AsyncMock()
        runtime = CodeRuntime(box, settings, cleaner("api-credential"), record, unit=("pytest", "-q"))
        write, finish = self.actions
        check = '{"action":"run_tests"}'
        self.next.side_effect = [check, write, '{"action":"changes"}', check, check,
                                 write, check, write, check, finish]
        await Orchestrator().run(CodingTask("agent_task", "修复"), runtime=runtime)
        commands = [call.args[0] for call in box.exec.await_args_list]
        self.assertEqual([c for c in commands if c[0] == "pytest"], [["pytest", "-q"]] * 2)
        feedback = str(self.next.await_args)
        self.assertIn("broken ***", feedback)
        self.assertNotIn("api-credential", feedback + str(record.await_args_list))
        self.assertIn('["write", "a.py"]', feedback)
        self.assertIn("次数已用完", feedback)

    async def test_sandbox_check_requires_binding_and_unchanged_tree(self):
        check = '{"action":"run_tests"}'
        for raw in (check, '{"action":"run_tests","text":"unexpected"}'):
            self.next.side_effect = [raw]
            with self.assertRaises(SandboxError):
                await run_code(self.box, settings, "自测")
        self.assertFalse(self.box.calls)
        self.next.side_effect = [self.actions[0], check]
        runtime = CodeRuntime(self.box, settings, str, AsyncMock(), unit=("fixed",),
                              snapshot=AsyncMock(side_effect=["before", "after"]))
        with self.assertRaisesRegex(SandboxError, "自测改变了代码"):
            await Orchestrator().run(CodingTask("agent_task", "测试"), runtime=runtime)

    async def test_custom_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            self.runner(llm=dict(base_url="https://custom.invalid/v1"))

    async def test_registered_credential_only_passed_to_checkout(self):
        runner = Runner(self.box, self.runner(branch='main').payload, self.emit, repo_token="registered-token")
        await runner.run(False, orchestrator=Orchestrator())
        self.checkout.assert_awaited_once_with(self.box, runner.payload.repo_url, "main", "registered-token")
        self.assertNotIn("registered-token", str(self.box.calls))

    async def test_clone_or_test_failure_stops_pipeline(self):
        self.checkout.side_effect = SandboxError("github-credential")
        failed = await self.runner().run(False, orchestrator=Orchestrator())
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn("github-credential", failed['summary'])
        self.next.assert_not_awaited()
        self.box.results["tests/unit"] = CommandResult(1, "api-credential", "")
        result = await self.runner().run(True, orchestrator=Orchestrator())
        self.assertEqual(result["test_result"]["status"], "failed")
        self.assertEqual(self.box.calls[-1][0], "tests/unit")
        self.assertNotIn("api-credential", str(self.emitted))

    async def test_reject_command_invalid_json_and_unsafe_path(self):
        for raw in ['{"action":"shell","text":"id"}', '{}', 'invalid', '{"action":"read","path":"../x"}']:
            self.next.side_effect = [raw]
            with self.assertRaises(SandboxError):
                await run_code(self.box, settings, '需求')
        self.assertFalse(self.box.calls)

    async def test_limit_and_secret_redaction(self):
        config = settings.model_copy(update={'code_agent_max_steps': 1})
        with self.assertRaisesRegex(SandboxError, '最大操作次数'):
            await run_code(self.box, config, '任务 api-credential', 'api-credential')
        self.assertNotIn('api-credential', str(self.next.await_args))
        self.next.side_effect = ['{"action":"finish","summary":"api-credential"}']
        self.assertEqual((await run_code(self.box, config, '任务', 'api-credential'))[0], '***')

    def test_file_tool_rejects_links_credentials_and_overwrite(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'a').write_text('abc')
            (root / 'link').symlink_to(root / 'a')
            (root / '.env').write_text('secret')
            (root / 'hard').hardlink_to(root / 'a')
            def invoke(**args):
                return subprocess.run([sys.executable, '-I', '-c', FILE_TOOL, json.dumps(args)],
                                      cwd=temp, capture_output=True)
            for path in ['link', 'hard', '.env', '.git/config', '../x', '/tmp/x']:
                self.assertNotEqual(invoke(action='read', path=path).returncode, 0)
                self.assertNotEqual(invoke(action='write', path=path, text='edit').returncode, 0)
            (root / 'hard').unlink()
            self.assertEqual(invoke(action='replace', path='a', old='b', text='NEW').returncode, 0)
            self.assertEqual((root / 'a').read_text(), 'aNEWc')

    async def test_git_diff_uses_literal_filenames_and_head_and_tail(self):
        metadata = ":100644 100644 aaa bbb M\0-f\0:000000 100644 aaa bbb A\0路 径\n名\0:100644 000000 aaa bbb D\0*.js\0\0"
        body = b"diff --git a/-f b/-f\n+" + b"z" * 4300 + b"end\ndiff --git a/x b/x\n+\xff\ndiff --git a/*.js b/*.js\n-abc\n"
        self.box.raw = metadata.encode() + body
        runner = Runner(self.box, self.runner().payload, self.emit, base_commit="b" * 40)
        await runner.run(True, orchestrator=Orchestrator())
        changes = await runner.changes()
        self.assertEqual([(c["file_path"], c["change_type"]) for c in changes],
                         [("-f", "modified"), ("路 径\n名", "added"), ("*.js", "deleted")])
        self.assertEqual(len(changes[0]["diff"]), 4000)
        self.assertTrue(changes[0]["diff"].startswith("diff --git"))
        self.assertTrue(changes[0]["diff"].endswith("end\n"))
        self.assertTrue(changes[0]["truncated"])
        self.assertFalse(changes[1]["truncated"])
        self.assertEqual(runner.patch, body)
        self.assertIn("--literal-pathspecs", self.box.calls[-1][1])
        self.assertEqual(self.box.calls[-1][1][-2:], ["b" * 40, "--"])
        self.box.results["diff"] = CommandResult(1, "", "")
        with self.assertRaises(SandboxError):
            await runner.changes()
        self.assertIsNone(runner.patch)

    async def test_no_changes_or_credentials_disable_patch_download(self):
        runner = self.runner()
        await runner.run(True, orchestrator=Orchestrator())
        self.assertEqual(await runner.changes(), [])
        self.assertIsNone(runner.patch)
        self.assertIn("无文件改动", runner.patch_error)
        self.box.raw = b":100644 100644 aaa bbb M\0a\0\0diff --git a/a b/a\n+api-credential\n"
        self.assertNotIn("api-credential", str(await runner.changes()))
        self.assertIsNone(runner.patch)
        self.assertIn("敏感", runner.patch_error)

    async def test_non_git_workspace_cannot_produce_a_patch(self):
        self.box.results['add'] = CommandResult(128, '', 'not a git repository')
        runner = self.runner()
        await runner.run(True, orchestrator=Orchestrator())
        with self.assertRaises(SandboxError):
            await runner.changes()
        self.assertIsNone(runner.patch)


class ModelTransportTest(IsolatedAsyncioTestCase):
    async def test_native_protocols_and_secret_transport(self):
        messages = [{'role': 'user', 'content': 'task'}]
        for thinking in ('disabled', 'enabled'):
            config = settings.model_copy(update=dict(deepseek_api_key=SecretStr('test-secret'),
                deepseek_thinking=thinking, deepseek_base_url='https://model.invalid/', deepseek_model='deepseek-flash'))
            body = dict(choices=[dict(message=dict(content='{"action":"finish","summary":"ok"}'))])
            response = httpx.Response(200, json=body, request=httpx.Request('POST', 'https://model.invalid'))
            with patch.object(httpx.AsyncClient, 'post', return_value=response) as post:
                self.assertEqual(await run_code(None, config, 'task'), ('ok', False))
                self.assertEqual(post.await_args.args[0], 'https://model.invalid/chat/completions')
                request = post.await_args.kwargs['json']
                self.assertEqual(request['model'], 'deepseek-flash')
                self.assertEqual(request['thinking'], {'type': thinking})
                self.assertEqual(request['messages'][0]['role'], 'system')
                self.assertEqual(request['messages'][1:], messages)
                self.assertEqual(post.await_args.kwargs['headers']['Authorization'], 'Bearer test-secret')
                self.assertNotIn('test-secret', str(post.await_args.kwargs['json']))
                config.deepseek_base_url = 'https://user:secret@model.invalid'
                with self.assertRaises(SandboxError):
                    await run_code(None, config, 'task')
                post.assert_awaited_once()
