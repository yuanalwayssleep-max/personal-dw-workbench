import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Password = Annotated[str, StringConstraints(min_length=8, max_length=20)]


def validate_password(value: str) -> str:
    if not re.search(r'[a-zA-Z]', value) or not re.search(r'[0-9]', value):
        raise ValueError('密码需为 8-20 位，且同时包含字母和数字')
    return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024, repr=False)

    @field_validator('username')
    @classmethod
    def normalize_username(cls, value):
        value = value.strip().lower()
        if not value:
            raise ValueError('请输入用户名')
        return value


class RegisterRequest(LoginRequest):
    password: Password = Field(repr=False)
    confirm_password: str = Field(repr=False)

    @field_validator('username')
    @classmethod
    def registration_username(cls, value):
        if not re.fullmatch(r'[a-z0-9_]{4,20}', value):
            raise ValueError('用户名需为 4-20 位字母、数字或下划线')
        return value

    @field_validator('password')
    @classmethod
    def registration_password(cls, value):
        return validate_password(value)

    @model_validator(mode='after')
    def matching_passwords(self):
        if self.password != self.confirm_password:
            raise ValueError('两次输入的密码不一致')
        return self


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    new_password: Password = Field(repr=False)

    @field_validator('new_password')
    @classmethod
    def password_rule(cls, value):
        return validate_password(value)
