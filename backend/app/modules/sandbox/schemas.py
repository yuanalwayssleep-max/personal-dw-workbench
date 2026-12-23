"""仅接收结构化服务配置，禁止传入任意 Compose 指令或主机挂载路径。"""
import re
import shlex
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, model_validator

Id = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128, pattern=r'^[^\x00-\x1f]+$')]
Key = Annotated[str, StringConstraints(max_length=128, pattern=r'^[A-Za-z_][A-Za-z0-9_]*$')]
Label = Annotated[str, StringConstraints(max_length=63, pattern=r'^[a-z][a-z0-9_-]*$')]
Status = Literal['saving', 'new', 'starting', 'running', 'stopping', 'stopped', 'error']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)


def path_valid(path):
    return re.fullmatch(r'/[a-zA-Z0-9_./-]*', path) and '..' not in path.split('/')


class ServiceConfig(Input):
    serviceName: Label
    serviceType: Literal['normal', 'development'] = 'normal'
    imageId: Id
    workingDir: str = Field('', max_length=512)
    command: str = Field('', max_length=2048, pattern=r'^[^\x00\r\n]*$')
    ports: list[str] = Field(default_factory=list, max_length=32)
    environment: dict[Key, SecretStr | None] = Field(default_factory=dict, max_length=64)
    volumes: list[str] = Field(default_factory=list, max_length=32)

    @model_validator(mode='after')
    def check(self):
        if self.workingDir and not path_valid(self.workingDir):
            raise ValueError('工作目录必须使用容器内绝对路径')
        self.command = self.command.strip()
        try:
            shlex.split(self.command)
        except ValueError:
            raise ValueError('启动命令引号不匹配') from None
        for port in self.ports:
            if not re.fullmatch(r'[1-9][0-9]{0,4}:[1-9][0-9]{0,4}', port) or max(map(int, port.split(':'))) > 65535:
                raise ValueError('端口格式为 主机端口:容器端口，范围 1 至 65535')
        paths = set()
        for volume in self.volumes:
            name, _, path = volume.partition(':')
            if (not re.fullmatch(r'[a-z][a-z0-9_-]{0,62}', name) or len(path) > 512
                    or not path_valid(path) or path == '/' or path in paths):
                raise ValueError('数据卷格式为 卷名:/容器目录，不能挂载主机目录或重复挂载点')
            paths.add(path)
        for secret in self.environment.values():
            if secret is not None:
                value = secret.get_secret_value()
                if len(value) > 4096 or re.search(r"[\x00\r\n']", value) or value.endswith('\\'):
                    raise ValueError('变量值须为单行，不能含单引号或以反斜杠结尾，最长 4096 字符')
        return self


class ImageSelection(Input):
    serverId: Id
    imageIds: list[Id] = Field(min_length=1, max_length=32)
    sandboxName: Name

    @model_validator(mode='after')
    def distinct_images(self):
        if len(set(self.imageIds)) != len(self.imageIds):
            raise ValueError('不能重复选择同一镜像')
        return self


class SandboxConfig(Input):
    sandboxName: Name
    serverId: Id
    services: list[ServiceConfig] = Field(min_length=1, max_length=32)
    updatedAt: str | None = Field(None, max_length=48)

    @model_validator(mode='after')
    def unique(self):
        if len({s.serviceName for s in self.services}) != len(self.services):
            raise ValueError('同一沙箱内服务名称不能重复')
        ports = [p.split(':')[0] for s in self.services for p in s.ports]
        if len(ports) != len(set(ports)):
            raise ValueError('同一沙箱内主机端口不能重复')
        return self
