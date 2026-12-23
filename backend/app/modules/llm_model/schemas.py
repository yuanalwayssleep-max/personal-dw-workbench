from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .connectivity import normalize_url

Status = Literal['untested', 'available', 'unavailable']


class ModelEdit(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, hide_input_in_errors=True)

    model_name: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=1, max_length=512)
    provider: str = Field(min_length=1, max_length=128)
    api_key: SecretStr | None = None
    remark: str | None = Field(default=None, max_length=500)

    @field_validator('model_name', 'provider', 'remark')
    @classmethod
    def check_text(cls, value: str | None) -> str | None:
        if value and '\x00' in value:
            raise ValueError('不能包含空字符')
        return value

    @field_validator('base_url')
    @classmethod
    def check_url(cls, value: str) -> str:
        return normalize_url(value)

    @field_validator('api_key', mode='before')
    @classmethod
    def check_key(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            if not value.isascii() or not value.isprintable() or ' ' in value or len(value) > 8192:
                raise ValueError('API Key 格式无效')
        return value


class ModelCreate(ModelEdit):
    api_key: SecretStr


class ModelState(BaseModel):
    id: int
    status: Status
    last_test_at: datetime | None
    last_test_error: str | None
    updated_at: datetime

    @field_validator('last_test_at', 'updated_at', 'created_at', check_fields=False)
    @classmethod
    def as_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(timezone.utc) if value else None


class ModelRow(ModelState):
    model_name: str
    base_url: str
    provider: str
    remark: str | None
    created_at: datetime


class ProbeResult(ModelState):
    duration_ms: int
