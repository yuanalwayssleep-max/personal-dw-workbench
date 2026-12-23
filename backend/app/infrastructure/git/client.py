"""Git 子进程、凭据传递与仓库访问。"""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


class GitError(Exception):
    """Git 调用失败，异常消息不包含命令参数或凭据。"""


def child_environment():
    # 只传递子进程所需的环境变量，避免继承数据库和模型密钥。
    env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'TMPDIR', 'SYSTEMROOT') if key in os.environ}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_LFS_SKIP_SMUDGE='1', GIT_CONFIG_NOSYSTEM='1', GIT_LITERAL_PATHSPECS='1',
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='https', GIT_ATTR_NOSYSTEM='1')
    return env


@contextmanager
def git_credentials(token):
    env = child_environment()
    if not token:
        yield env
        return
    # token 仅存在 Git 子进程环境中；不放命令行、URL、脚本内容或 Git 配置。
    with TemporaryDirectory(prefix='git-credential-') as directory:
        script = Path(directory) / 'askpass.sh'
        script.write_text('#!/bin/sh\ncase "$1" in\n*Username*) printf "%s\\n" "x-access-token" ;;\n*) printf "%s\\n" "$WORKBENCH_GIT_TOKEN" ;;\nesac\n')
        script.chmod(0o700)
        env.update(GIT_ASKPASS=str(script), WORKBENCH_GIT_TOKEN=token)
        yield env


GIT = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'credential.helper=', '-c', 'core.quotePath=false',
       '-c', 'http.followRedirects=false']


def git_capture(arguments, root, timeout=10):
    try:
        result = subprocess.run(GIT + arguments, cwd=root, env=child_environment(),
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError('Git 不可用或执行超时') from exc
    if result.returncode:
        # 调用方如需 Git 诊断应在日志中脱敏后输出，异常本身不带潜在凭据。
        raise GitError('Git 操作失败，请查看当前阶段日志')
    return result
