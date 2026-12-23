"""代码仓库接口请求及驼峰响应字段。"""
from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit, urlunsplit
import re
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator, model_validator

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CodeRepoEdit(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True, hide_input_in_errors=True)
    project_desc: NonBlank = Field(alias='projectDesc', max_length=1024)
    default_branch: NonBlank = Field(default='main', alias='defaultBranch', max_length=128)
    access_token: SecretStr | None = Field(default=None, alias='accessToken', max_length=1024)
    clear_access_token: bool = Field(default=False, alias='clearAccessToken')

    @field_validator('access_token')
    @classmethod
    def valid_token(cls, value):
        if value and re.search(r'[\s\x00-\x1f\x7f]', value.get_secret_value()):
            raise ValueError('访问凭据不能包含空白或控制字符')
        return value

    @model_validator(mode='after')
    def credential_action(self):
        if self.clear_access_token and self.access_token and self.access_token.get_secret_value():
            raise ValueError('不能同时设置和清除访问凭据')
        return self

    @field_validator('default_branch')
    @classmethod
    def valid_branch(cls, value):
        if (value.startswith(('-', '/', '.')) or value.endswith(('/', '.', '.lock'))
                or '..' in value or '@{' in value or '//' in value or value == '@'
                or re.search(r'[\s\x00-\x1f\x7f~^:?*\[\\]', value)
                or any(part.startswith('.') or part.endswith('.lock') for part in value.split('/'))):
            raise ValueError('分支名称非法')
        return value


class CodeRepoCreate(CodeRepoEdit):
    repo_url: NonBlank = Field(alias='repoUrl', max_length=512)

    @field_validator('repo_url')
    @classmethod
    def valid_url(cls, value):
        try:
            parsed = urlsplit(value)
            _ = parsed.port  # 同时验证端口格式与范围。
        except ValueError as exc:
            raise ValueError('仓库地址非法') from exc
        if (parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or re.search(r'[\s\x00-\x1f\x7f]', value)):
            raise ValueError('仓库地址仅支持无内嵌凭据的HTTP或HTTPS地址')
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/'), '', ''))


class CodeRepoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
    id: int
    repo_url: str = Field(serialization_alias='repoUrl')
    project_desc: str = Field(serialization_alias='projectDesc')
    default_branch: str = Field(serialization_alias='defaultBranch')
    has_access_token: bool = Field(serialization_alias='hasAccessToken')
    sync_status: str = Field(serialization_alias='syncStatus')
    fail_reason: str | None = Field(serialization_alias='failReason')
    last_sync_time: datetime | None = Field(serialization_alias='lastSyncTime')
    created_time: datetime = Field(serialization_alias='createdTime')
    updated_time: datetime = Field(serialization_alias='updatedTime')
