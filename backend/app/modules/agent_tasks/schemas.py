"""智能问答的代码任务指令。请求凭据不参与序列化和响应。"""
import re
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.code_repository.schemas import CodeRepoCreate, CodeRepoEdit, NonBlank


def _https(value: str) -> str:
    try:
        url = CodeRepoCreate.valid_url(value)
    except ValueError:
        raise ValueError("请输入无内嵌凭据的 HTTPS 地址") from None
    if not url.startswith("https://") or "\\" in url:
        raise ValueError("请输入无内嵌凭据的 HTTPS 地址")
    return url


HttpsUrl = Annotated[NonBlank, Field(max_length=2048), AfterValidator(_https)]
Seconds = Annotated[int, Field(gt=0, le=2_147_483_647, strict=True)]
TaskId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class SandboxConfig(_Request):
    keep_alive: bool = Field(default=False, strict=True)
    command_timeout_seconds: Seconds = 600


class TaskRequest(_Request):
    project_id: NonBlank | None = Field(default=None, max_length=64)
    task_id: TaskId | None = None
    requirement: NonBlank = Field(max_length=200000)
    repo_url: HttpsUrl
    branch: NonBlank | None = Field(default=None, max_length=128)
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    timeout_seconds: Seconds = 1800

    @field_validator("requirement")
    @classmethod
    def valid_requirement(cls, value):
        if "\x00" in value:
            raise ValueError("需求文档不能包含空字符")
        return value

    @field_validator("repo_url")
    @classmethod
    def valid_repo(cls, value):
        if not urlsplit(value).path:
            raise ValueError("请输入完整仓库地址")
        return value

    @field_validator("branch")
    @classmethod
    def valid_branch(cls, value):
        return CodeRepoEdit.valid_branch(value) if value is not None else None


def parse_command(question: str) -> TaskRequest | tuple[str, str]:
    """聊天记录会持久化，指令只能使用服务端的模型配置。"""
    command = question.removeprefix("/code_agent ").strip()
    match = re.fullmatch(r"(get|cancel)\s+([A-Za-z0-9_-]{1,128})", command)
    if match:
        return match[1], match[2]
    return TaskRequest.model_validate_json(command)
