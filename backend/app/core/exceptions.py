"""沿用已有接口 detail 结构，只接收允许对外展示的业务信息。"""
from fastapi import HTTPException


class BusinessError(HTTPException):
    def __init__(self, status: int, code: str | int, message: str, *, fields: dict[str, str] | None = None):
        detail = {'code': code, 'message': message}
        if fields is not None:
            detail['fields'] = fields
        super().__init__(status, detail)

    @classmethod
    def validation(cls, fields: dict[str, str], message: str | None = None):
        return cls(400, 'VALIDATION_ERROR', message or next(iter(fields.values()), '表单校验失败'), fields=fields)
