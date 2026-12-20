"""内置问数节点。将通用聊天和结构化需求文档统一转换为纯文本。"""

import json
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agents.common import AgentInput, AgentNode
from app.agents.require_agent import generate_requirement_document
from app.services.requirement_templates import TEMPLATE_MAP

from .router import requirement_code

SYSTEM_PROMPT = Path(__file__).with_name("sys_prompt.md").read_text(encoding="utf-8").strip()


def general_node(model: BaseChatModel) -> AgentNode:
    async def reply(state: AgentInput) -> str:
        response = await model.ainvoke([
            {"role": "system", "content": SYSTEM_PROMPT},
            *state["history"],
            {"role": "user", "content": state["question"]},
        ])
        return response.text

    return AgentNode("general", lambda _: True, reply)


def requirement_node(agent: CompiledStateGraph) -> AgentNode:
    # 原图继续服务需求工作流。问数只保留业务表里的历史，重试和删除不会留下重复检查点。
    documents = agent.copy(update={"checkpointer": False})

    async def reply(state: AgentInput) -> str:
        code = requirement_code(state)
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
        sections = await generate_requirement_document(
            documents, prompt, node_code=code, thread_id=f"data-qa:{state['conversation_id']}:requirement",
        )
        return "\n\n".join([template["output_name"]] + [
            part["title"] + "\n" + sections[part["key"]] for part in template["sections"]
        ])

    return AgentNode("requirement", lambda state: requirement_code(state) is not None, reply)
