"""全局提示词维护。分类来自工作台定义，不读取个人任务或启动 CLI。"""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, tuple_, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessError
from app.modules.prompt.defaults import DEFAULT_PROMPTS
from app.modules.prompt.models import Prompt
from app.modules.prompt.schemas import PromptSort, PromptWrite
from app.workflow import definition


def invalid(field, message):
    raise BusinessError.validation({field: message})


def categories(parent_id=None):
    stages = dict(definition.STAGES)
    if parent_id is None:
        return stages
    if parent_id not in stages:
        return {}
    if parent_id == 'analysis':
        return {code: name for code, name, _ in definition.ANALYSIS_STEPS}
    if parent_id == 'development':
        return dict(zip(definition.TYPES, definition.NAMES, strict=True))
    return {}


def workbench_defaults(db: Session) -> dict[str, str]:
    """设计和编码按分类读取最新有效正文。准备、联调与发布命令不受模板控制。"""
    # 管理端使用子节点 CODING，工作台沿用原有的 development 字段。
    pairs = [('analysis', code) for code in categories('analysis')] + [('development', 'CODING')]
    query = (select(Prompt.cat_l2_id, Prompt.content)
             .where(tuple_(Prompt.cat_l1_id, Prompt.cat_l2_id).in_(pairs),
                    Prompt.content.regexp_match(r'\S'))
             .distinct(Prompt.cat_l2_id)
             .order_by(Prompt.cat_l2_id, Prompt.update_time.desc(), Prompt.id.desc()))
    try:
        return DEFAULT_PROMPTS | {'development' if code == 'CODING' else code: content
                                  for code, content in db.execute(query)}
    except SQLAlchemyError:
        raise HTTPException(503, '读取工作台提示词失败，请稍后重试') from None


def values(body: PromptWrite):
    first = categories().get(body.catL1Id)
    if first is None:
        invalid('catL1Id', '一级分类不存在，请重新选择')
    second = categories(body.catL1Id).get(body.catL2Id)
    if second is None:
        invalid('catL2Id', '二级分类不存在或不属于当前一级分类，请重新选择')
    return dict(cat_l1_id=body.catL1Id, cat_l1_name=first, cat_l2_id=body.catL2Id,
                cat_l2_name=second, content=body.content, update_time=datetime.now(timezone.utc).replace(tzinfo=None))


def timestamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')


class PromptService:
    def list(self, db: Session, page_no: int, page_size: int, sort: PromptSort = 'created_desc'):
        total = db.scalar(select(func.count()).select_from(Prompt))
        order = (Prompt.id.asc(),) if sort == 'id_asc' else (Prompt.create_time.desc(), Prompt.id.desc())
        rows = db.scalars(select(Prompt).order_by(*order)
                          .offset((page_no - 1) * page_size).limit(page_size))
        return {'total': total, 'records': [
            dict(id=row.id, catL1Id=row.cat_l1_id, catL1Name=row.cat_l1_name,
                 catL2Id=row.cat_l2_id, catL2Name=row.cat_l2_name, content=row.content,
                 createBy=row.create_by, createTime=timestamp(row.create_time), updateTime=timestamp(row.update_time))
            for row in rows
        ]}

    @staticmethod
    def _write(db, statement, failure):
        # RETURNING 让更新、删除与存在性判断在同一条 SQL 中完成。
        try:
            record_id = db.scalar(statement.returning(Prompt.id))
            if record_id is None:
                raise HTTPException(404, '记录不存在或已删除')
            db.commit()
            return record_id
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(500, failure) from None

    def create(self, db: Session, body: PromptWrite, user_id: str):
        data = values(body)
        statement = insert(Prompt).values(**data, create_by=user_id, create_time=data['update_time'])
        return {'id': self._write(db, statement, '保存失败，请重试')}

    def update(self, db: Session, record_id: int, body: PromptWrite):
        statement = update(Prompt).where(Prompt.id == record_id).values(**values(body))
        self._write(db, statement, '保存失败，请重试')

    def delete(self, db: Session, record_id: int):
        statement = delete(Prompt).where(Prompt.id == record_id)
        self._write(db, statement, '删除失败，请重试')
