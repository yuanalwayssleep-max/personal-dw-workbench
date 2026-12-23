"""从页面模板构建三个节点的严格结构化输出，避免维护两套章节。"""
import sys
from typing import Annotated, Any, Literal, Union, cast

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, create_model
from typing_extensions import TypeForm

from .templates import TEMPLATES, LEGACY_TEMPLATES, PROPOSAL_TEMPLATE


class StrictDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


SectionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100000)]
OUTPUT_MODELS: dict[str, type[BaseModel]] = {}
CHECKPOINT_TYPES: list[tuple[str, str]] = []

for template, suffix in [(t, "") for t in LEGACY_TEMPLATES] + [(t, "V2") for t in [*TEMPLATES, PROPOSAL_TEMPLATE]]:
    name = "".join(word.title() for word in template["code"].split("_"))
    # 字段名由模板决定，静态检查器无法将它们与 create_model 的配置参数区分开。
    section_fields: dict[str, Any] = {
        ("schema_design" if part["key"] == "schema" else part["key"]): (
            SectionText,
            Field(alias=part["key"], description=part["title"] + "：" + part["hint"]),
        )
        for part in template["sections"]
    }
    sections = create_model(
        f"{name}Sections{suffix}",
        __base__=StrictDocument,
        **section_fields,
    )
    globals()[sections.__name__] = sections
    CHECKPOINT_TYPES.append((__name__, sections.__name__))
    node_code_type = cast(TypeForm[str], Literal[template["code"]])
    document = create_model(
        f"{name}Document{suffix}",
        __base__=StrictDocument,
        node_code=(node_code_type, Field(description="必须与本次要求的节点一致")),
        sections=(sections, Field(description=template["output_name"] + "的完整章节")),
    )

    if suffix == "V2":
        OUTPUT_MODELS[template["code"]] = document
    globals()[document.__name__] = document
    CHECKPOINT_TYPES.append((__name__, document.__name__))

DocumentOutput = Union[tuple(OUTPUT_MODELS.values())]

# LangGraph 按写入时的完整模块名恢复模型。仅为两代旧输出模块登记同一组文档和章节类。
_legacy_modules = ("app.agents.require_agent.output", "app.agents.requirement.output")
if not __name__.startswith("app."):
    _legacy_modules = ()
for _module in _legacy_modules:
    sys.modules.setdefault(_module, sys.modules[__name__])
CHECKPOINT_TYPES += [(module, name) for module in _legacy_modules for _, name in CHECKPOINT_TYPES]
