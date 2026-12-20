"""单工作线程、一个等候名额的仓库同步队列，由FastAPI生命周期管理。"""
import logging
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import update
from app.models.code_repo import CodeRepo
from app.services.code_repo_service import CodeRepoService

logger = logging.getLogger(__name__)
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
        with self.sessions() as db:
            db.execute(update(CodeRepo).where(CodeRepo.sync_status == 'SYNCING').values(
                sync_status='FAILED', fail_reason='同步中断', updated_time=datetime.utcnow()))
            db.commit()

    def start(self, db, repo_id):
        row = self.service.get(db, repo_id, lock=True)
        if row.sync_status == 'SYNCING':
            raise HTTPException(409, '同步中，请稍候')
        if not self.slots.acquire(blocking=False):
            raise HTTPException(409, '同步队列已满，请稍后重试')
        try:
            row.sync_status, row.fail_reason = 'SYNCING', None
            row.updated_time = datetime.utcnow()
            db.commit()
            # 在工作线程可能改为SUCCESS之前，冻结202响应快照。
            from app.schemas.code_repo import CodeRepoRead
            result = CodeRepoRead.model_validate(row).model_dump(by_alias=True)
            self.executor.submit(self.run, repo_id)
            return result
        except Exception:
            self.slots.release()
            db.rollback()
            with self.sessions() as repair:
                repair.execute(update(CodeRepo).where(CodeRepo.id == repo_id,
                    CodeRepo.sync_status == 'SYNCING').values(sync_status='FAILED', fail_reason='同步任务启动失败'))
                repair.commit()
            raise

    def clone(self, url, branch, destination):
        env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_LFS_SKIP_SMUDGE': '1'}
        try:
            subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'protocol.file.allow=never',
                '-c', 'protocol.ext.allow=never', 'clone', '--depth', '1', '--single-branch', '--no-tags',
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

    def run(self, repo_id):
        try:
            with self.sessions() as db:
                row = self.service.get(db, repo_id)
                url, branch = row.repo_url, row.default_branch
            with TemporaryDirectory(prefix='workbench-code-repo-') as temporary:
                root = Path(temporary) / 'source'
                self.clone(url, branch, root)
                files = self.read_files(root)
                with self.sessions() as db:
                    row = self.service.get(db, repo_id, lock=True)
                    if row.sync_status != 'SYNCING':
                        return
                    now = datetime.utcnow()
                    self.service.replace_notes(db, row, files, now)
                    row.sync_status, row.fail_reason = 'SUCCESS', None
                    row.last_sync_time = row.updated_time = now
                    db.commit()
        except Exception as exc:
            reason = str(exc) if isinstance(exc, SyncFailure) else '知识库写入或源码读取失败'
            logger.warning('仓库同步失败 repo_id=%s error=%s', repo_id, type(exc).__name__)
            with self.sessions() as db:
                db.execute(update(CodeRepo).where(CodeRepo.id == repo_id).values(
                    sync_status='FAILED', fail_reason=reason[:512], updated_time=datetime.utcnow()))
                db.commit()
        finally:
            self.slots.release()

    def close(self):
        # 等待已接收任务完成，保证临时目录与数据库连接先于引擎关闭。
        self.executor.shutdown(wait=True)
