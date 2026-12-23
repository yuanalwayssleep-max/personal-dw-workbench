"""环境数据库连接的表单契约，凭据和附加参数保留原文。"""
import re
from ipaddress import IPv6Address
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

ConnectionName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class ConnectionParams(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)

    dbType: Literal['hive', 'spark', 'mysql', 'postgre']
    host: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    port: int = Field(strict=True, ge=1, le=65535)
    databaseName: str | None = Field(None, max_length=128)
    username: str | None = Field(None, max_length=128)
    password: SecretStr | None = Field(None, max_length=255)
    extraParams: str | None = None

    @field_validator('*', mode='before')
    @classmethod
    def no_null_bytes(cls, value):
        if isinstance(value, str) and '\0' in value:
            raise ValueError('不能包含空字符')
        return value

    @field_validator('host')
    @classmethod
    def single_host(cls, value):
        # 不允许通过主机字段添加 数据库驱动 属性、其他目标地址或端口。
        if ':' in value:
            if value.startswith('[') and value.endswith(']'):
                value = value[1:-1]
            if '%' not in value:
                return str(IPv6Address(value))
        if not re.fullmatch(r'[\w.-]+', value) or not value.strip('.-'):
            raise ValueError('主机地址无效')
        return value

    @field_validator('databaseName', 'username', mode='before')
    @classmethod
    def optional_text(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator('databaseName')
    @classmethod
    def safe_database(cls, value):
        # Hive2 会先解码路径，再按分号解析连接属性，不能只依赖 URL 编码。
        if value and re.search(r'[;/?#\\\x00-\x1f]', value):
            raise ValueError('数据库名不能包含连接参数')
        return value


class ConnectionWrite(ConnectionParams):
    connName: ConnectionName


class ConnectionTest(ConnectionParams):
    id: int | None = Field(None, strict=True, ge=1, le=9223372036854775807)
    connName: ConnectionName | None = None


def validation_fields(errors):
    messages = {
        'envId': '环境编号无效', 'id': '连接编号无效', 'connName': '请输入连接名称',
        'dbType': '请选择支持的数据库类型', 'host': '请输入有效的主机地址',
        'port': '端口必须是 1 到 65535 之间的整数', 'username': '用户名格式无效',
        'databaseName': '数据库名格式无效', 'password': '密码格式无效', 'extraParams': '附加参数格式无效',
    }
    fields = {}
    for item in errors:
        name = item['loc'][-1]
        if name not in messages or item['type'] == 'extra_forbidden':
            fields['body'] = '请检查请求字段'
        elif item['type'] in ('string_too_long', 'too_long'):
            fields[name] = f"长度不能超过 {item['ctx']['max_length']} 个字符"
        else:
            fields[name] = messages[name]
    return fields
