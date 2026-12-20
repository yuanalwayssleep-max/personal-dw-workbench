"""需求分析Agent：根据需求想法和已有文档编写三阶段交付文档。"""

from pathlib import Path

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel

from app.agents.common import create_chat_model
from app.services.requirement_templates import render_document
from app.agents.require_agent.output import DocumentOutput, OUTPUT_MODELS

with (Path(__file__).resolve().parent / "sys_prompt.md").open("r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()


def create_requirement_agent(
    *,
    checkpointer: BaseCheckpointSaver,
    http_client=None,
    http_async_client=None,
    model: BaseChatModel | None = None,
):
    """由FastAPI启动时调用，连接和HTTP客户端生命周期由调用方管理。"""
    if model is None:
        model = create_chat_model(http_client=http_client, http_async_client=http_async_client)
    return create_agent(
        model=model, tools=[], system_prompt=SYSTEM_PROMPT, checkpointer=checkpointer,
        response_format=ToolStrategy(
            schema=DocumentOutput,
            handle_errors="输出结构不符合要求，请仅调用本次指定节点的文档工具，完整填写所有章节。",
        ),
    )


async def analyze_requirement(agent, content: str, *, thread_id: str) -> str:
    """使用稳定的thread_id持久保存同一会话，返回文档草稿。"""
    if not content.strip():
        raise ValueError("需求分析输入不能为空")
    if not thread_id.strip():
        raise ValueError("需求分析thread_id不能为空")

    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": content}]},
        config={"configurable": {"thread_id": thread_id}},
    )
    if result.get("structured_response") is not None:
        document = result["structured_response"]
        data = document.model_dump(by_alias=True) if isinstance(document, BaseModel) else document
        code = data["node_code"]
        validated = OUTPUT_MODELS[code].model_validate(data)
        return render_document(code, validated.sections.model_dump(by_alias=True))
    message = result["messages"][-1]
    if isinstance(message.content, str):
        return message.content
    return "\n".join(
        block["text"]
        for block in message.content
        if isinstance(block, dict) and block.get("type") == "text"
    )


async def generate_requirement_document(agent, content: str, *, node_code: str, thread_id: str) -> dict[str, str]:
    """仅接受指定节点的完整章节。是否保存检查点由调用方传入的 Agent 决定。"""
    if not content.strip() or not thread_id.strip() or node_code not in OUTPUT_MODELS:
        raise ValueError("需求文档生成参数无效")
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": content}]},
        config={"configurable": {"thread_id": thread_id}, "recursion_limit": 12},
    )
    document = result.get("structured_response")
    if isinstance(document, BaseModel):
        document = document.model_dump(by_alias=True)
    validated = OUTPUT_MODELS[node_code].model_validate(document)
    return validated.sections.model_dump(by_alias=True)
