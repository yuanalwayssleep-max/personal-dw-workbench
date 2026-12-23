"""按当前服务实例返回启动时生成的架构，权限与模型调度日志一致。"""
from fastapi import APIRouter, Depends, HTTPException, Response

from app.agents.orchestrator_agent import Orchestrator
from app.core.dependencies import get_orchestrator_agent
from app.core.response import ok
from .schemas import ArchitectureResponse

router = APIRouter(prefix="/agents", tags=["Agent 架构"])


@router.get("/architecture", response_model=ArchitectureResponse, summary="当前部署的 Agent 架构")
def get_architecture(response: Response, agent: Orchestrator = Depends(get_orchestrator_agent)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if agent.architecture is None:
        raise HTTPException(503, "本次启动未能生成 Agent 架构图，请检查后端启动日志。")
    return ok(agent.architecture)
