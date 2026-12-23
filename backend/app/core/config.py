from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND = Path(__file__).resolve().parents[2]
DATA_HOME = Path.home() / "personal-dw-workbench-data"


class ProjectCommands(BaseModel):
    """仅接受服务端配置的参数数组，不把模型输出或任务文案拼入命令。"""
    model_config = ConfigDict(extra='forbid', frozen=True)
    sandbox_id: int | None = Field(default=None, gt=0, le=2**63 - 1, strict=True)
    # 既有 container 字段指定 Compose 服务名，实际容器 ID 在沙箱准备阶段核实。
    container: str | None = None
    python_venv: bool = Field(default=False, strict=True)
    prepare: list[str] = []
    unit: list[str] = ['python3', '-m', 'pytest', 'tests/unit']
    regression: list[str] = ['python3', '-m', 'pytest', 'tests/regression']
    deploy: list[str] = []
    health: list[str] = []
    target: str = ''
    repo_id: int | None = None


class Settings(BaseSettings):
    app_name: str = "Personal DW Workbench API"
    app_env: Literal["dev", "prod"]
    debug: bool = True
    dev_database_url: SecretStr | None = Field(default=None, exclude=True)
    dev_psycopg_database_url: SecretStr | None = Field(default=None, exclude=True)
    prod_database_url: SecretStr | None = Field(default=None, exclude=True)
    prod_psycopg_database_url: SecretStr | None = Field(default=None, exclude=True)
    dev_development_root: Path = DATA_HOME / "dev/development-workbench"
    prod_development_root: Path = DATA_HOME / "prod/development-workbench"
    deepseek_api_key: SecretStr | None = None
    qa_attachment_root: Path | None = None
    dev_qa_attachment_root: Path | None = None
    qa_image_input: Literal["inline", "disabled"] = "inline"
    model_log_enabled: bool = True
    model_log_retention_days: int = Field(default=30, ge=1, le=3650)
    model_log_compression_level: int = Field(default=3, ge=1, le=15)
    model_log_max_bytes: int = Field(default=5242880, ge=1024, le=67108864)
    model_log_queue_max_items: int = Field(default=128, ge=1, le=4096)
    model_log_queue_max_bytes: int = Field(default=33554432, ge=1024, le=536870912)
    model_log_cleanup_batch_size: int = Field(default=500, ge=1, le=5000)
    deepseek_model: str = "deepseek-flash"
    deepseek_thinking: Literal["disabled", "enabled"] = "disabled"
    deepseek_base_url: str = "https://api.deepseek.com"
    custom_api_key: SecretStr | None = None
    code_dev_encryption_key: SecretStr | None = None
    # 未指定时由 AsyncSSH 读取运行后端的用户的 ~/.ssh/known_hosts。
    ssh_known_hosts: Path | None = None
    github_access_token: SecretStr | None = None
    code_agent_max_steps: int = Field(default=40, ge=1, le=150)
    code_agent_projects: dict[str, ProjectCommands] = Field(default_factory=dict)
    development_timeout_seconds: int = Field(default=1800, ge=10, le=14400)

    model_config = SettingsConfigDict(
        env_file=BACKEND / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    @property
    def database_url(self) -> str:
        url = self.dev_database_url if self.app_env == "dev" else self.prod_database_url
        if not url:
            raise ValueError(f"缺少 {self.app_env.upper()}_DATABASE_URL")
        return url.get_secret_value()

    @property
    def psycopg_database_url(self) -> SecretStr:
        url = self.dev_psycopg_database_url if self.app_env == "dev" else self.prod_psycopg_database_url
        if not url:
            raise ValueError(f"缺少 {self.app_env.upper()}_PSYCOPG_DATABASE_URL")
        return url

    @property
    def development_root(self) -> Path:
        root = self.dev_development_root if self.app_env == "dev" else self.prod_development_root
        return (BACKEND / root.expanduser()).resolve()

    @property
    def attachment_root(self) -> Path:
        override = self.dev_qa_attachment_root if self.app_env == "dev" else self.qa_attachment_root
        return self._attachment_path(override, self.development_root)

    @staticmethod
    def _attachment_path(override: Path | None, workspace: Path) -> Path:
        if override is not None:
            return (BACKEND / override.expanduser()).resolve()
        return (workspace.parent / "qa-attachments").resolve()

    @model_validator(mode="after")
    def check_database(self):
        business = self.database_url
        checkpoint = self.psycopg_database_url.get_secret_value()
        if not business.startswith("postgresql+psycopg2://") or not checkpoint.startswith("postgresql://"):
            raise ValueError("数据库连接必须使用 postgresql+psycopg2:// 和 postgresql://")
        try:
            url = make_url(business)
            pg = conninfo_to_dict(checkpoint)
            target = (url.host, url.port or 5432, url.database, url.username)
            other = (pg.get("host"), int(pg.get("port", 5432)), pg.get("dbname"), pg.get("user"))
        except (ArgumentError, ProgrammingError, ValueError):
            raise ValueError("数据库连接格式无效") from None
        if not all(target) or target != other:
            raise ValueError("两个数据库连接需明确指定相同的主机、端口、数据库和账号")
        if {"host", "hostaddr", "port", "user", "dbname", "service"} & url.query.keys() or "hostaddr" in pg or "service" in pg:
            raise ValueError("禁止通过附加参数覆盖数据库目标")
        if self.app_env == "dev":
            if url.database == "personal_dw_workbench":
                raise ValueError("禁止开发环境连接本机生产库")
            if self.prod_database_url:
                try:
                    prod = make_url(self.prod_database_url.get_secret_value())
                except (ArgumentError, ValueError):
                    raise ValueError("无法核实生产库与开发库隔离") from None
                if target[:3] == (prod.host, prod.port or 5432, prod.database):
                    raise ValueError("开发和生产不能使用同一个数据库")
            prod_root = (BACKEND / self.prod_development_root.expanduser()).resolve()
            if self.attachment_root == self._attachment_path(self.qa_attachment_root, prod_root):
                raise ValueError("开发和生产不能使用同一个附件目录")
            if self.development_root == prod_root:
                raise ValueError("开发和生产不能使用同一个工作区")
            self.prod_database_url = self.prod_psycopg_database_url = None
        else:
            self.dev_database_url = self.dev_psycopg_database_url = None
        return self


settings = Settings()
