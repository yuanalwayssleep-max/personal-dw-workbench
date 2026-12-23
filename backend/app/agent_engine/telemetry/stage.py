"""按实际调用作用域传递阶段，覆盖 SDK 重试，退出时恢复父上下文。"""
from contextlib import contextmanager
from contextvars import ContextVar

NODES = {
    "requirement_proposal": "需求提出",
    "product_design": "产品设计",
    "technical_solution": "技术方案设计",
    "acceptance_criteria": "验收标准设计",
}
STAGES = {
    "orchestrator_plan": "主 Agent 规划",
    "orchestrator_review": "主 Agent 复核",
    "chat_answer": "智能问答",
    "attachment_answer": "附件问答",
    **NODES,
    "code_advice": "代码咨询",
    "code_development": "代码开发",
}
_current: ContextVar[tuple[str | None, str | None]] = ContextVar("model_stage", default=(None, None))


@contextmanager
def model_stage(stage: str | None, node: str | None = None):
    token = _current.set((stage, node))
    try:
        yield
    finally:
        _current.reset(token)


def stage_fields():
    stage, node = _current.get()
    return dict(call_stage=stage, business_node=node)
