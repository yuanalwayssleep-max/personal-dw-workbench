"""只公开架构图及生成时间。"""
from typing import Literal

from pydantic import BaseModel

from app.agent_engine.contracts import Architecture


class ArchitectureResponse(BaseModel):
    code: Literal[0]
    message: str
    data: Architecture
