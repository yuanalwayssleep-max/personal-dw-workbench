"""项目容器可能禁网。后端只取裸 Git 对象，在容器内检出与比较代码。"""
import asyncio
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from app.infrastructure.docker.client import SandboxError
from app.infrastructure.git.client import GIT, git_credentials

FLAGS = [*GIT, '--literal-pathspecs']
ENV = {'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_LFS_SKIP_SMUDGE': '1'}


def fetch(url, branch, token):
    parsed = urlsplit(url)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or not branch or branch.startswith('-')):
        raise SandboxError('仓库地址或分支不合法')
    if parsed.scheme != 'https' or parsed.netloc.lower() not in ('github.com', 'github.com:443'):
        token = ''
    try:
        with TemporaryDirectory() as tmp, git_credentials(token) as env:
            if parsed.scheme == 'http':
                env['GIT_ALLOW_PROTOCOL'] = 'http'
            def run(*args, **kw):
                return subprocess.run([*GIT, *args], cwd=tmp, env=env, check=True,
                                      stderr=subprocess.DEVNULL, timeout=180, **kw)

            run('clone', '--bare', '--single-branch', '--depth=1', '--no-tags', '--branch', branch,
                '--', url, '.', stdout=subprocess.DEVNULL)
            commit = run('rev-parse', 'HEAD', stdout=subprocess.PIPE).stdout.decode().strip()
            with (Path(tmp) / 'transfer.pack').open('w+b') as stream:
                run('pack-objects', '--stdout', '--revs', input=(commit + '\n').encode(), stdout=stream)
                if stream.tell() > 128 * 1024 * 1024:
                    raise SandboxError('仓库传输包超过 128 MiB')
                stream.seek(0)
                return commit, stream.read()
    except (OSError, subprocess.SubprocessError):
        raise SandboxError('拉取仓库失败，请检查登记分支、网络和仓库凭据') from None


async def git(box, *args, stdin=None):
    options = {'stdin': stdin} if stdin is not None else {}
    result = await box.exec([*FLAGS, *args], env=ENV, **options)
    if result.exit_code or result.truncated:
        raise SandboxError('项目沙箱内 Git 操作失败，请检查分支、目录和可用空间')
    return result.stdout.strip()


async def checkout(box, url, branch, token):
    commit, pack = await asyncio.to_thread(fetch, url, branch, token)
    await git(box, 'init', '-q')
    await git(box, 'index-pack', '--stdin', stdin=pack)
    result = await box.exec(['python3', '-I', '-c',
                             "import pathlib,sys; pathlib.Path('.git/shallow').write_text(sys.argv[1]+'\\n')", commit])
    if result.exit_code:
        raise SandboxError('写入浅克隆版本失败')
    await git(box, 'checkout', '-q', '-B', branch, commit)
    return commit


async def tree(box, commit):
    if not re.fullmatch('[0-9a-f]{40,64}', commit or '') or await git(box, 'rev-parse', 'HEAD') != commit:
        raise SandboxError('仓库基准版本已变化，请重新准备项目沙箱')
    await git(box, 'add', '-A', '--', '.')
    return await git(box, 'write-tree')
