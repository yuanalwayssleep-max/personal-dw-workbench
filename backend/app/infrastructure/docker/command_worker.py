"""随 docker exec 送入项目容器的标准库程序。只在容器内运行。"""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def main():
    root = Path(sys.argv[1])
    action, key = sys.argv[2:]
    os.umask(0o077)
    repo = root / 'repo'
    if action == 'create':
        root.mkdir(mode=0o700)
        repo.mkdir()
        (root / 'tmp').mkdir()
        return 0
    if not root.exists():
        return 0 if action == 'destroy' else 1
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        return 125
    if action == 'destroy':
        shutil.rmtree(root)
        return 0
    if repo.is_symlink() or not repo.is_dir():
        return 125
    if action == 'exists':
        return 0
    cancel = root / ('cancel-' + key)
    if action == 'cancel':
        cancel.touch(exist_ok=True)
        # 等原命令回收子进程后才允许调用方继续读取或释放目录。
        deadline = time.monotonic() + 3
        while cancel.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        return 0
    request = json.loads(sys.stdin.buffer.readline())
    temp = root / 'tmp'
    temp.mkdir(exist_ok=True)
    if temp.is_symlink() or temp.stat().st_uid != os.getuid():
        return 125
    env = {**request['env'], 'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': str(root),
           'LANG': 'C.UTF-8', 'TMPDIR': str(temp), 'GIT_TERMINAL_PROMPT': '0',
           'PIP_CACHE_DIR': str(root / '.cache/pip'), 'PYTHONUSERBASE': str(root / '.local'),
           'NPM_CONFIG_CACHE': str(root / '.npm'), 'NPM_CONFIG_PREFIX': str(root / '.local'),
           'PYTHONDONTWRITEBYTECODE': '1'}
    venv = root / 'venv'
    if (venv / 'pyvenv.cfg').is_file() and not venv.is_symlink():
        env.update(VIRTUAL_ENV=str(venv), PATH=str(venv / 'bin') + ':' + env['PATH'])
    limit = 16 * 1024 * 1024
    with tempfile.TemporaryFile(dir=temp) as stdin, tempfile.TemporaryFile(dir=temp) as out, tempfile.TemporaryFile(dir=temp) as err:
        shutil.copyfileobj(sys.stdin.buffer, stdin)
        stdin.seek(0)
        with subprocess.Popen(request['argv'], cwd=repo, env=env, stdin=stdin, stdout=out, stderr=err,
                              start_new_session=True) as proc:
            deadline = time.monotonic() + request['seconds']
            try:
                while proc.poll() is None:
                    if cancel.exists() or time.monotonic() >= deadline:
                        return 124
                    if out.tell() > limit or err.tell() > limit:
                        return 125
                    time.sleep(0.05)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                cancel.unlink(missing_ok=True)
            if out.tell() > limit or err.tell() > limit:
                return 125
            for stream, dest in [(out, sys.stdout.buffer), (err, sys.stderr.buffer)]:
                stream.seek(0)
                shutil.copyfileobj(stream, dest)
            return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode


if __name__ == '__main__':
    try:
        sys.exit(main())
    except OSError:
        sys.exit(126)
