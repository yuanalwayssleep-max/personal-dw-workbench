from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class WorkspaceProjectCreate(BaseModel):
    id: str
    name: str
    companyName: str
    description: Optional[str] = ""
    repoId: int | None = Field(default=None, strict=True, gt=0, le=9223372036854775807)
    environmentIds: list[int] = Field(default_factory=list)


class WorkspaceProjectUpdate(BaseModel):
    name: str
    companyName: str
    description: Optional[str] = ""
    repoId: int | None = Field(default=None, strict=True, gt=0, le=9223372036854775807)
    environmentIds: list[int] = Field(default_factory=list)


class WorkspaceProjectRead(BaseModel):
    id: str
    name: str
    companyName: str
    description: str
    environmentIds: list[int]
    repoId: int | None = None
    updatedAt: datetime
