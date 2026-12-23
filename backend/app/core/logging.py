"""请求上下文与执行日志。只记录服务端定义的事件和标识，禁止传入原始请求及模型内容。"""
from hashlib import sha256
import re

from app.agent_engine.telemetry.logging import get_logger, request_id

# 使用 Uvicorn 的运行日志配置，避免改写全局日志级别或给每个应用重复安装 handler。
trace = get_logger('uvicorn.error.workbench')


def task_reference(task_id: str) -> str:
    # Agent 任务允许由调用方自行指定 ID。只有 UUID 原样展示，其余使用固定长度摘要。
    if re.fullmatch(r'[0-9a-f]{32}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', task_id):
        return task_id
    return 'ref-' + sha256(task_id.encode()).hexdigest()[:16]


def log_execution(component: str, task_id: str | int, run_id: int | str, node: str, status: str):
    reference = task_reference(task_id) if isinstance(task_id, str) else task_id
    trace.info('execution component=%s task_id=%s run_id=%s node=%s status=%s',
               component, reference, run_id, node, status)
