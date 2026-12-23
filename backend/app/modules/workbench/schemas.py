"""开发工作台：任务输入与四节点执行请求。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ServerId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
Stage = Literal['analysis', 'development', 'testing', 'release']
AnalysisStep = Literal['product', 'technical', 'acceptance']
PromptNode = Literal['product', 'technical', 'acceptance', 'development', 'testing', 'release']


class DevelopmentCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Text = Field(max_length=128)
    repo_id: int = Field(gt=0)
    dev_server_id: ServerId
    requirement: Text = Field(max_length=100000)
    project_id: str | None = Field(default=None, max_length=64)
    deployment_target: str = Field(default='', max_length=512)
    deployment_instructions: str = Field(default='', max_length=10000)


class DevelopmentServerUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dev_server_id: ServerId
    expected_revision: int = Field(strict=True, gt=0)


class DevelopmentRun(BaseModel):
    model_config = ConfigDict(extra='forbid')
    stage: Stage
    analysis_step: AnalysisStep | None = None
    instruction: str = Field(default='', max_length=20000)
    confirm_release: bool = False
    expected_revision: int = Field(gt=0)


class DevelopmentDeployment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    deployment_target: Text = Field(max_length=512)
    deployment_instructions: Text = Field(max_length=10000)
    expected_revision: int = Field(gt=0)


class DevelopmentPrompts(BaseModel):
    model_config = ConfigDict(extra='forbid')
    prompts: dict[PromptNode, Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]]
    expected_revision: int = Field(gt=0)
