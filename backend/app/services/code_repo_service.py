"""仓库登记、分页与基于来源映射的知识条目原子替换。"""
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from app.models.code_repo import CodeRepo, CodeRepoNote
from app.models.knowledge import KnowledgeNote


class CodeRepoService:
    def get(self, db, repo_id, lock=False):
        stmt = select(CodeRepo).where(CodeRepo.id == repo_id)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = db.scalar(stmt)
        if row is None:
            raise HTTPException(404, '仓库不存在')
        return row

    def list(self, db, keyword, page, size):
        stmt = select(CodeRepo)
        if keyword and keyword.strip():
            stmt = stmt.where(CodeRepo.repo_url.icontains(keyword.strip(), autoescape=True))
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = list(db.scalars(stmt.order_by(CodeRepo.updated_time.desc(), CodeRepo.id.desc())
            .offset((page - 1) * size).limit(size)))
        return rows, total

    def create(self, db, payload):
        row = CodeRepo(**payload.model_dump())
        db.add(row)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if getattr(exc.orig, 'pgcode', None) == '23505':
                raise HTTPException(409, '该仓库已登记') from exc
            raise
        db.refresh(row)
        return row

    def edit(self, db, repo_id, payload):
        row = self.get(db, repo_id, lock=True)
        if row.sync_status == 'SYNCING':
            raise HTTPException(409, '同步中，请稍候')
        row.project_desc = payload.project_desc
        if 'default_branch' in payload.model_fields_set:
            row.default_branch = payload.default_branch
        row.updated_time = datetime.utcnow()
        db.commit()
        return row

    def clear_notes(self, db, repo_id):
        ids = select(CodeRepoNote.note_id).where(CodeRepoNote.repo_id == repo_id)
        db.execute(delete(KnowledgeNote).where(KnowledgeNote.id.in_(ids)))
        # 外键级联只删除来源映射；其他仓库和手工笔记均不受影响。
        db.flush()

    def replace_notes(self, db, row, files, synced_at):
        self.clear_notes(db, row.id)
        metadata = (f'仓库地址：{row.repo_url}\n项目描述：{row.project_desc}\n'
            f'默认分支：{row.default_branch}\n最近同步时间：{synced_at.isoformat()}')
        for path, content in [('', metadata), *files]:
            note = KnowledgeNote(title=(path or row.repo_url)[:256], note_type='code_repo',
                content=content if not path else f'文件路径：{path}\n\n{content}',
                summary=f'repo_id={row.id}', source_type='code_repo')
            db.add(note)
            db.flush()
            db.add(CodeRepoNote(repo_id=row.id, note_id=note.id, file_path=path))

    def remove(self, db, repo_id):
        row = self.get(db, repo_id, lock=True)
        if row.sync_status == 'SYNCING':
            raise HTTPException(409, '同步中，请稍候')
        try:
            self.clear_notes(db, repo_id)
            db.delete(row)
            db.commit()
        except Exception as exc:
            db.rollback()
            raise HTTPException(500, '知识库条目清理失败，仓库记录已保留') from exc
