"""服务器管理和 SSH 客户端共用的连接测试结果。"""
from typing import Literal

from pydantic import BaseModel, computed_field


class SshTestResult(BaseModel):
    code: Literal['SUCCESS', 'AUTH_FAILED', 'UNREACHABLE', 'TIMEOUT', 'INVALID_PARAM', 'INTERNAL']
    reason: Literal['HOST_KEY_UNVERIFIED'] | None = None
    message: str | None = None

    @computed_field
    @property
    def success(self) -> bool:
        return self.code == 'SUCCESS'
