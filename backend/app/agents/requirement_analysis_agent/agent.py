"""需求分析Agent：根据需求想法和已有文档编写三阶段交付文档。"""

from pathlib import Path

from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, ValidationError

from ...agent_engine.context import require_child
from ...agent_engine.engine import GuardedGraph, build_agent, invoke_agent
from .output import DocumentOutput, OUTPUT_MODELS

with (Path(__file__).resolve().parent / "sys_prompt.md").open("r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()


def create_requirement_agent(
    *,
    checkpointer: BaseCheckpointSaver | None,
    model: BaseChatModel,
) -> GuardedGraph:
    """模型和持久化连接由接入方提供。"""
    graph = build_agent(
        model=model, system_prompt=SYSTEM_PROMPT, checkpointer=checkpointer,
        response_format=ToolStrategy(
            schema=DocumentOutput,
            handle_errors="输出结构不符合要求，请仅调用本次指定节点的文档工具，完整填写所有章节。",
        ),
    )
    return GuardedGraph(graph, "conversation:requirement", "design")


class InvalidDocument(ValueError):
    """模型已返回，但文档不符合指定节点的结构。"""


async def generate_requirement_document(agent, content: str, *, node_code: str) -> dict[str, str]:
    """仅接受指定节点的完整章节，检查点策略由入口决定。"""
    require_child("design")
    if not content.strip() or node_code not in OUTPUT_MODELS:
        raise ValueError("需求文档生成参数无效")
    result = await invoke_agent(agent, content, recursion_limit=12, durability="exit")
    try:
        return document_sections(result, node_code)
    except ValidationError:
        raise InvalidDocument("请按指定节点和章节结构返回完整文档") from None


def document_sections(result: dict, node_code: str) -> dict[str, str]:
    document = result.get("structured_response")
    if isinstance(document, BaseModel):
        document = document.model_dump(by_alias=True)
    validated = OUTPUT_MODELS[node_code].model_validate(document)
    return validated.sections.model_dump(by_alias=True)
