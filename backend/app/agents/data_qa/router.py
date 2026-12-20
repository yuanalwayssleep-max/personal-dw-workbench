"""按注册顺序选择一个回复节点，识别需求文档类型及后续补充指令。"""

from collections.abc import Sequence

from app.agents.common import AgentInput, AgentNode


def select_agent(state: AgentInput, nodes: Sequence[AgentNode]) -> str:
    # 注册表将通用问答放在最后，前面的节点匹配后立即停止。
    return next(node.name for node in nodes if node.matches(state))


def _document_code(question: str) -> str | None:
    if any(word in question for word in ("验收标准", "验收文档", "验收条目")):
        return "acceptance_criteria"
    if any(word in question for word in ("技术方案", "技术设计", "技术文档")):
        return "technical_solution"
    if any(word in question for word in ("需求分析", "分析需求", "梳理需求", "需求文档", "产品设计", "产品需求", "prd")):
        return "product_design"
    return None


def requirement_code(state: AgentInput) -> str | None:
    question = state["question"].lower()
    code = _document_code(question)
    if code or not question.startswith(("继续", "补充", "修改", "调整", "完善", "再加", "重写")):
        return code
    if state["history"]:
        previous_title = state["history"][-1]["content"].partition("\n")[0]
        return _document_code(previous_title)
    return None
