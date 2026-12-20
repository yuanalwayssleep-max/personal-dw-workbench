from __future__ import annotations
from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NodeCode = Literal['requirement_proposal', 'product_design', 'technical_solution', 'acceptance_criteria']


class StrictInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RequirementCreate(StrictInput):
    title: Annotated[NonBlank, Field(max_length=200)]
    category: Literal['business', 'data', 'technical'] = 'business'
    company_name: str
    project_id: str
    owner: str = Field(default="", max_length=100)
    background: str = Field(default="", max_length=50000)
    idea: str = Field(default='', max_length=100000)
    due_date: date | None = None
    idempotency_key: Annotated[NonBlank, Field(max_length=100)]


class RequirementCommand(StrictInput):
    expected_revision: int = Field(ge=1)
    idempotency_key: Annotated[NonBlank, Field(max_length=100)]
    operator: Annotated[NonBlank, Field(max_length=100)]


class RequirementRename(RequirementCommand):
    title: Annotated[NonBlank, Field(max_length=200)]


class ResourceRef(StrictInput):
    kind: Literal['model', 'standard', 'glossary', 'metric']
    id: int = Field(gt=0)


class RequirementUpdate(RequirementCommand):
    sections: dict[str, str]
    output_version_id: int | None = Field(default=None, gt=0)
    supplementary_materials: str = Field(default='', max_length=100000)
    resources: list[ResourceRef] = Field(default_factory=list, max_length=50)


class RequirementMetadata(RequirementCommand):
    title: Annotated[NonBlank, Field(max_length=200)]
    owner: Annotated[NonBlank, Field(max_length=100)]
    due_date: date | None = None


class RequirementAdvice(RequirementUpdate):
    instruction: Annotated[NonBlank, Field(max_length=10000)]


class RequirementGenerate(RequirementCommand):
    instruction: str = Field(default="", max_length=10000)
