from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    app_name: str = "Personal DW Workbench API"
    app_env: str = "dev"
    debug: bool = True
    database_url: str
    # psycopg / LangGraph Checkpointer使用标准PostgreSQL URI，不带SQLAlchemy驱动后缀。
    psycopg_database_url: SecretStr | None = None
    deepseek_api_key: SecretStr | None = None
    deepseek_model: str = "deepseek-flash"
    deepseek_base_url: str = "https://api.deepseek.com"
    custom_api_key: SecretStr | None = None
    custom_base_url: str | None = None
    # 本机Milvus连接；启用认证时通过MILVUS_TOKEN填写user:password或服务Token。
    milvus_uri: str = "http://127.0.0.1:19530"
    milvus_db_name: str = "default"
    milvus_token: SecretStr | None = None
    milvus_timeout: float = Field(default=30.0, gt=0)
    scheduler_timezone: str = 'Asia/Shanghai'

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )


settings = Settings()
