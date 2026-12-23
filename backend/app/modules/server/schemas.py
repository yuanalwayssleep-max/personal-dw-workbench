"""服务器配置请求，响应不暴露连接密钥。"""
import re
from ipaddress import ip_address
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Status = Annotated[int, Field(strict=True, ge=0, le=1)]


class ConfigRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True, hide_input_in_errors=True)

    @field_validator('*', mode='before')
    @classmethod
    def no_null(cls, value):
        if isinstance(value, str) and '\x00' in value:
            raise ValueError('字段不能包含空字符')
        return value


class ServerFields(ConfigRequest):
    name: NonBlank = Field(max_length=64)
    cloud_provider: Literal['腾讯云', '阿里云'] | None = Field(default=None, alias='cloudProvider')
    host: NonBlank = Field(max_length=128)
    port: int = Field(default=22, strict=True, ge=1, le=65535)
    account: str | None = Field(default=None, max_length=64)
    credential: SecretStr | None = Field(default=None, max_length=16384)
    remark: str | None = Field(default=None, max_length=255)

    @field_validator('account', 'remark')
    @classmethod
    def trim_optional(cls, value):
        return value.strip() or None if value is not None else None


class ServerCreate(ServerFields):
    status: Status = 1


class ServerUpdate(ServerFields):
    pass


class SshTestById(BaseModel):
    """传入 ID 时只使用库内完整配置，忽略同一请求中可能附带的主机和凭据。"""

    model_config = ConfigDict(extra='ignore', hide_input_in_errors=True)
    id: int = Field(strict=True, gt=0, le=2**63 - 1)


class SshTestForm(ConfigRequest):
    """未保存的表单。兼容服务器管理页的 account、credential 字段名。"""

    host: NonBlank = Field(max_length=128)
    port: int = Field(default=22, strict=True, ge=1, le=65535)
    username: NonBlank = Field(max_length=64, validation_alias=AliasChoices('username', 'account'))
    password: SecretStr = Field(max_length=16384, validation_alias=AliasChoices('password', 'credential'))

    @field_validator('port', mode='before')
    @classmethod
    def default_port(cls, value):
        return 22 if value is None or (isinstance(value, str) and not value.strip()) else value

    @field_validator('host')
    @classmethod
    def validate_host(cls, value: str) -> str:
        try:
            return str(ip_address(value))
        except ValueError:
            pass
        hostname = value.removesuffix('.').encode('idna').decode('ascii')
        if re.fullmatch(r'[0-9.]+', hostname) or not all(
            re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?', part)
            for part in hostname.split('.')
        ):
            raise ValueError('主机地址格式不正确')
        return hostname

    @field_validator('password')
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        # 旧配置的同一字段也可存私钥，不能把私钥当作登录密码发给远端。
        text = value.get_secret_value().strip()
        if not text or re.match(r'-----BEGIN [^\n]*PRIVATE KEY-----|PuTTY-User-Key-File-', text):
            raise ValueError('请提供登录密码')
        return value


class StatusUpdate(ConfigRequest):
    status: Status
