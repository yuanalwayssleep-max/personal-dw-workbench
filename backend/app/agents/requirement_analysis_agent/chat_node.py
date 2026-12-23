"""将会话中的需求设计指令交给需求分析 Agent，仅返回文档文本。"""

import json

from ...agent_engine import AgentInput, AgentNode
from ...agent_engine.context import trace_metadata
from ...agent_engine.telemetry.stage import model_stage
from ...agent_engine.engine import GuardedGraph

from .agent import document_sections
from .templates import TEMPLATE_MAP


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


def requirement_node(agent: GuardedGraph) -> AgentNode:
    async def reply(state: AgentInput) -> str:
        code = state.get("document_code") or requirement_code(state)
        if code is None:
            raise ValueError("未识别需求文档类型")
        template = TEMPLATE_MAP[code]
        prompt = json.dumps({
            "node_code": code,
            "document_name": template["output_name"],
            "required_sections": template["sections"],
            "history": state["history"],
            "idea": state["question"],
        }, ensure_ascii=False)
        # 继承父图的线程和节点命名空间，单独传 thread_id 会覆盖子图命名空间。
        with model_stage(code, code):
            result = await agent.ainvoke({"messages": [{"role": "user", "content": prompt}]},
                                        config={"recursion_limit": 12, "metadata": trace_metadata()})
        sections = document_sections(result, code)
        return "\n\n".join([template["output_name"]] + [
            part["title"] + "\n" + sections[part["key"]] for part in template["sections"]
        ])

    return AgentNode("requirement", lambda state: requirement_code(state) is not None, reply)
