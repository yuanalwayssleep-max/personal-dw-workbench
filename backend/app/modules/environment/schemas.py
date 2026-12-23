from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, computed_field, field_validator, model_validator

from app.shared.schemas import ORMModel


class EnvironmentEntrypointRead(ORMModel):
    id: int
    entry_type: str
    entry_name: str
    entry_url: str
    description: Optional[str] = None
    display_order: int


class CapabilityProfileRead(ORMModel):
    id: int
    capability_type: str
    capability_level: str
    source_type: str
    adapter_key: Optional[str] = None


class EnvironmentRead(ORMModel):
    id: int
    environment_code: str
    company_name: str
    environment_name: str
    environment_type: str
    account_name: Optional[str] = None
    has_account_password: bool
    query_portal_url: Optional[str] = None
    network_mode: str
    dialect: str
    timezone: str
    description: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def account_password(self) -> None:
        # 兼容将响应直接用作编辑表单的客户端，响应对象只持有配置状态。
        return None


class EnvironmentDetailRead(EnvironmentRead):
    entrypoints: list[EnvironmentEntrypointRead] = []
    capabilities: list[CapabilityProfileRead] = []


class EnvironmentWrite(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    company_name: str
    environment_name: str
    environment_type: Literal["系统", "数据库连接"]
    account_name: Optional[str] = None
    account_password: SecretStr | None = Field(default=None, max_length=256)
    query_portal_url: Optional[str] = None
    network_mode: str
    dialect: str
    timezone: str
    description: Optional[str] = None
    is_active: bool = True
    project_ids: list[str] = Field(default_factory=list)

    @field_validator("account_password", mode="before")
    @classmethod
    def normalize_password(cls, value):
        if isinstance(value, str):
            if "\0" in value:
                raise ValueError("密码不能包含空字符")
            return value.strip() or None
        return value


class EnvironmentCreate(EnvironmentWrite):
    environment_code: str


class EnvironmentUpdate(EnvironmentWrite):
    clear_account_password: StrictBool = False

    @model_validator(mode="after")
    def validate_password_change(self):
        if self.clear_account_password and self.account_password:
            raise ValueError("不能同时设置和清除密码")
        return self
