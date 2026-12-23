"""单文件上传和本人图片预览，沿用统一登录依赖。"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from python_multipart.exceptions import MultipartParseError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.core.response import ok
from .attachments import AttachmentService
from .file_content import MAX_BYTES, SIZE_ERROR
from .schemas import Attachment, Result

router = APIRouter(prefix="/qa/attachment", tags=["智能问答附件"])
FORM = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}
}}}}}


@router.post("/upload", response_model=Result[Attachment], openapi_extra=FORM)
async def upload(request: Request, user: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    # 鉴权完成后才读取请求体。同时限制无 Content-Length 的分块传输和 multipart 临时文件。
    async def limited():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_BYTES + 65536:
                raise MultiPartException(SIZE_ERROR)
            yield chunk

    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "multipart/form-data":
        raise HTTPException(422, "请使用表单上传单个附件")
    # 登录依赖已完成只读查询，避免慢速上传长期占用数据库连接。
    await run_in_threadpool(db.rollback)
    try:
        form = await MultiPartParser(request.headers, limited(), max_files=1, max_fields=0).parse()
    except (MultiPartException, MultipartParseError) as exc:
        if getattr(exc, "message", "") == SIZE_ERROR:
            raise HTTPException(413, SIZE_ERROR) from None
        raise HTTPException(422, "每次请求只能上传一个有效附件") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not file.filename:
            raise HTTPException(422, "请选择附件")
        data = await file.read(MAX_BYTES + 1)
        return ok(await run_in_threadpool(AttachmentService(db, user).upload, file.filename, data))
    finally:
        await form.close()


@router.get("/{attachment_id}/preview", response_class=Response)
def preview(attachment_id: UUID, user: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    data, mime = AttachmentService(db, user).preview(str(attachment_id))
    return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store",
                                                   "X-Content-Type-Options": "nosniff"})
