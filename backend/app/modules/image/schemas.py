"""镜像拉取表单和服务端唯一的预设清单。"""
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, field_validator


@dataclass(frozen=True)
class DockerImagePreset:
    label: str
    image: str
    match_tag: bool = False


PRESETS = {
    'nodejs': DockerImagePreset('Node.js', 'node:latest'),
    'python': DockerImagePreset('Python', 'python:latest'),
    'java': DockerImagePreset('Java', 'eclipse-temurin:latest'),
    'mysql': DockerImagePreset('MySQL', 'mysql:latest'),
    'postgresql': DockerImagePreset('PostgreSQL', 'postgres:latest'),
    'redis': DockerImagePreset('Redis', 'redis:latest'),
    'nginx': DockerImagePreset('Nginx', 'nginx:latest'),
    'git': DockerImagePreset('Git', 'alpine/git:latest'),
}


class PullRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)

    serverId: int = Field(strict=True, gt=0, le=2**63 - 1)
    images: list[str] = Field(min_length=1, max_length=len(PRESETS))

    @field_validator('images')
    @classmethod
    def validate_images(cls, images):
        if any(key not in PRESETS for key in images):
            raise ValueError('包含非法镜像项')
        return images


def invalid_message(errors):
    for error in errors:
        if error['loc'][1:2] == ('images',):
            if error['type'] in ('missing', 'too_short') or error.get('input') is None:
                return '请至少选择一个镜像'
            if error['type'] == 'too_long':
                return f'最多选择 {len(PRESETS)} 个镜像'
            return '包含非法镜像项，请选择预设镜像'
    if any(error['loc'][1:2] == ('serverId',) for error in errors):
        return '请选择服务器'
    return '请检查请求字段'


class ImageBuildRequest(BaseModel):
    """只接受软件选择与本地镜像标识，不接受宿主路径、Docker 参数或任意脚本。"""
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)

    serverId: int = Field(strict=True, gt=0, le=2**63 - 1)
    imageRecordId: int = Field(strict=True, gt=0, le=2**63 - 1)
    imageId: str = Field(pattern=r'^sha256:[0-9a-f]{64}$')
    repository: str = Field(max_length=255, pattern=r'^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$')
    tag: str = Field(default='latest', pattern=r'^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$')
    tools: list[str] = Field(min_length=1, max_length=6)
