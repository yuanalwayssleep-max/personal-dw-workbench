"""按当前用户管理私有附件。文件名仅用于展示，存储路径由服务端生成。"""
from base64 import b64encode
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.agents.chat_agent.attachments import AttachmentContext
from app.core.config import settings
from app.core.database import commit_on_success
from app.core.logging import get_logger
from .file_content import prepare_file
from .models import QaAttachment
from .schemas import Attachment, Message

logger = get_logger(__name__)
EMPTY_TIP = "该附件未能识别文字，回答可能不包含其内容"
VISION_TIP = "当前版本暂不支持图片内容理解"


def _path(key: str) -> Path:
    return settings.attachment_root / str(UUID(key))


def remove_files(keys: list[str]) -> None:
    for key in keys:
        try:
            _path(key).unlink(missing_ok=True)
        except OSError:
            logger.warning("问答附件文件清理失败 attachment=%s", key)


def view(row: QaAttachment) -> Attachment:
    preview = f"/api/v1/qa/attachment/{row.id}/preview" if row.file_type == "image" else None
    return Attachment(attachmentId=row.id, fileName=row.file_name, fileSize=row.file_size,
                      fileType=row.file_type, previewUrl=preview, extractStatus=row.extract_status)


def present(message: Message, rows: list[QaAttachment]) -> None:
    if message.role == "user":
        message.attachments = [view(row) for row in rows]
        message.attachmentIds = [row.id for row in rows]
    tips = []
    if any(row.extract_status != "success" for row in rows):
        tips.append(EMPTY_TIP)
    if any(row.vision_skipped for row in rows):
        tips.append(VISION_TIP)
    message.attachmentTip = "；".join(tips)


class AttachmentService:
    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.owner = user_id

    def upload(self, filename: str, data: bytes) -> Attachment:
        prepared = prepare_file(filename, data)
        key = str(uuid4())
        image = prepared.mime.startswith("image/")
        row = QaAttachment(id=key, user_id=self.owner, file_name=filename, file_size=len(data),
                           file_type="image" if image else "file", mime_type=prepared.mime,
                           storage_path=key, extract_status=prepared.status, extract_text=prepared.text,
                           vision_skipped=image and settings.qa_image_input == "disabled")
        path = _path(key)
        created = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                created = True
                path.chmod(0o600)
                stream.write(prepared.data)
            with commit_on_success(self.db):
                self.db.add(row)
                result = view(row)
            return result
        except Exception as exc:
            if created:
                remove_files([key])
            logger.warning("问答附件保存失败 type=%s", type(exc).__name__)
            raise HTTPException(500, "附件上传失败，请重试") from None

    def preview(self, key: str) -> tuple[bytes, str]:
        row = self.db.get(QaAttachment, key)
        if row is None:
            raise HTTPException(404, "附件不存在")
        if row.user_id != self.owner:
            raise HTTPException(403, "无权访问该附件")
        if row.file_type != "image":
            raise HTTPException(422, "仅支持预览图片")
        try:
            return _path(row.storage_path).read_bytes(), row.mime_type
        except OSError:
            raise HTTPException(404, "图片不可用") from None

    def bind(self, keys: list[str], mid: int) -> None:
        if not keys:
            return
        rows = self.db.scalars(select(QaAttachment).where(
            QaAttachment.id.in_(keys), QaAttachment.user_id == self.owner
        ).order_by(QaAttachment.id).with_for_update().execution_options(populate_existing=True)).all()
        if len(rows) != len(keys):
            raise HTTPException(403, "附件不存在或无权使用")
        if any(row.message_id is not None for row in rows):
            raise HTTPException(409, "附件已发送，请重新上传")
        for row in rows:
            row.message_id = mid
            row.position = keys.index(row.id) + 1

    def decorate(self, messages: list[Message]) -> None:
        ids = {item.reply_to_id or item.id for item in messages}
        if not ids:
            return
        grouped = defaultdict(list)
        for row in self.db.scalars(select(QaAttachment).where(
                QaAttachment.user_id == self.owner, QaAttachment.message_id.in_(ids)
        ).order_by(QaAttachment.position)):
            grouped[row.message_id].append(row)
        for item in messages:
            present(item, grouped[item.reply_to_id or item.id])

    def context(self, mid: int) -> AttachmentContext:
        rows = self.db.scalars(select(QaAttachment).options(undefer(QaAttachment.extract_text)).where(
            QaAttachment.user_id == self.owner, QaAttachment.message_id == mid
        ).order_by(QaAttachment.position)).all()
        if not rows:
            raise HTTPException(404, "提问附件已失效")
        ctx = AttachmentContext()
        for row in rows:
            ctx.documents.append({"name": row.file_name, "text": row.extract_text})
            if row.file_type == "image":
                if settings.qa_image_input == "disabled":
                    ctx.skipped = True
                    continue
                try:
                    data = b64encode(_path(row.storage_path).read_bytes()).decode("ascii")
                    ctx.images.append(f"data:{row.mime_type};base64,{data}")
                except OSError:
                    ctx.skipped = True
        return ctx
