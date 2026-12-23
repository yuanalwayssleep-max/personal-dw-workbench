"""单工作线程、一个等候名额的仓库同步队列，由FastAPI生命周期管理。"""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import BoundedSemaphore
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import func, select, update
from app.core.task_lock import lock_key, open_lock_session, try_task_lock
from app.core.logging import get_logger, log_execution
from app.modules.code_repository.models import CodeRepo
from app.modules.code_repository.service import CodeRepoService
from app.infrastructure.git.client import git_credentials
from app.core.credentials import redact

logger = get_logger(__name__)
EXTENSIONS = {'.java', '.sql', '.py', '.js', '.ts', '.vue', '.md', '.xml', '.yml', '.yaml'}
SKIP_DIRS = {'.git', 'node_modules', 'target', 'dist'}
MAX_FILE_SIZE = 1024 * 1024


class SyncFailure(Exception):
    pass


class CodeRepoSyncService:
    def __init__(self, sessions):
        self.sessions = sessions
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='code-repo-sync')
        self.slots = BoundedSemaphore(2)
        self.service = CodeRepoService()

    def recover_interrupted(self):
        # 先锁仓库行，再尝试同一把任务锁。其他进程正在同步或排队的记录保持原状。
        with self.sessions.begin() as db:
            rows = db.scalars(select(CodeRepo).where(CodeRepo.sync_status == 'SYNCING')
                              .with_for_update(skip_locked=True)).all()
            for row in rows:
                if db.scalar(select(func.pg_try_advisory_xact_lock(lock_key('repo', row.id)))):
                    row.sync_status = 'FAILED'
                    row.fail_reason = '同步中断'
                    row.updated_time = datetime.utcnow()

    def _failed(self, repo_id, started_at, reason):
        with self.sessions.begin() as db:
            db.execute(update(CodeRepo).where(
                CodeRepo.id == repo_id, CodeRepo.sync_status == 'SYNCING',
                CodeRepo.updated_time == started_at,
            ).values(sync_status='FAILED', fail_reason=reason[:512], updated_time=datetime.utcnow()))

    def start(self, db, repo_id):
        row = self.service.get(db, repo_id, lock=True)
        if row.sync_status == 'SYNCING':
            raise HTTPException(409, '同步中，请稍候')
        if not self.slots.acquire(blocking=False):
            raise HTTPException(409, '同步队列已满，请稍后重试')
        owner = None
        started_at = datetime.utcnow()
        committed = False
        try:
            owner = open_lock_session(db.get_bind())
            if not try_task_lock(owner, 'repo', repo_id):
                raise HTTPException(409, '同步中，请稍候')
            row.sync_status, row.fail_reason = 'SYNCING', None
            row.updated_time = started_at
            from app.modules.code_repository.schemas import CodeRepoRead
            result = CodeRepoRead.model_validate(row).model_dump(by_alias=True)
            db.commit()
            committed = True
            # 受理后由工作线程接管锁与队列名额，排队期间也不能被启动恢复覆盖。
            self.executor.submit(copy_context().run, self.run, repo_id, started_at, owner)
            return result
        except Exception:
            try:
                db.rollback()
                if committed:
                    self._failed(repo_id, started_at, '同步任务启动失败')
            finally:
                self.slots.release()
                if owner is not None:
                    owner.close()
            raise

    def clone(self, url, branch, destination, token=''):
        try:
            with git_credentials(token) as env:
                env['GIT_ALLOW_PROTOCOL'] = 'https:http'
                subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'protocol.file.allow=never',
                    '-c', 'protocol.ext.allow=never', '-c', 'http.followRedirects=false',
                    'clone', '--depth', '1', '--single-branch', '--no-tags',
                    '-b', branch, '--', url, str(destination)], env=env,
                    capture_output=True, timeout=600, check=True)
        except subprocess.TimeoutExpired as exc:
            raise SyncFailure('拉取超时') from exc
        except subprocess.CalledProcessError as exc:
            stderr = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, bytes) else str(exc.stderr)
            reason = '分支不存在' if 'Remote branch' in stderr and 'not found' in stderr else '地址无法访问或仓库为空'
            raise SyncFailure(reason) from exc
        except OSError as exc:
            raise SyncFailure('Git不可用或临时目录无法写入') from exc

    def read_files(self, root):
        files = []
        for parent, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (Path(parent) / d).is_symlink())
            for name in sorted(names):
                path = Path(parent) / name
                if path.is_symlink() or path.suffix.lower() not in EXTENSIONS or not path.is_file():
                    continue
                if path.stat().st_size > MAX_FILE_SIZE:
                    continue
                raw = path.read_bytes()
                if len(raw) > MAX_FILE_SIZE or b'\x00' in raw:
                    continue
                try:
                    content = raw.decode('utf-8-sig')
                except UnicodeDecodeError:
                    continue
                relative = path.relative_to(root).as_posix()
                if len(relative) <= 2048:
                    files.append((relative, content))
        if not files:
            raise SyncFailure('仓库为空或无可读取的白名单源码文件')
        return files

    def run(self, repo_id, started_at, owner):
        context = ('repository', repo_id, started_at.isoformat(), 'sync')
        try:
            log_execution(*context, 'running')
            with self.sessions() as db:
                row = self.service.get(db, repo_id)
                if row.sync_status != 'SYNCING' or row.updated_time != started_at:
                    return
                url, branch = row.repo_url, row.default_branch
                token = self.service.credential(row)
            with TemporaryDirectory(prefix='workbench-code-repo-') as temporary:
                root = Path(temporary) / 'source'
                self.clone(url, branch, root, token)
                files = self.read_files(root)
                if token:
                    files = [(path, redact(content, token)) for path, content in files]
                with self.sessions() as db:
                    row = self.service.get(db, repo_id, lock=True)
                    if row.sync_status != 'SYNCING' or row.updated_time != started_at:
                        return
                    now = datetime.utcnow()
                    self.service.replace_notes(db, row, files, now)
                    row.sync_status, row.fail_reason = 'SUCCESS', None
                    row.last_sync_time = row.updated_time = now
                    db.commit()
                    log_execution(*context, 'success')
        except Exception as exc:
            reason = str(exc) if isinstance(exc, SyncFailure) else '知识库写入或源码读取失败'
            logger.warning('仓库同步失败 repo_id=%s error=%s', repo_id, type(exc).__name__)
            self._failed(repo_id, started_at, reason)
            log_execution(*context, 'failed')
        finally:
            self.slots.release()
            owner.close()

    def close(self):
        # 等待已接收任务完成，保证临时目录与数据库连接先于引擎关闭。
        self.executor.shutdown(wait=True)
