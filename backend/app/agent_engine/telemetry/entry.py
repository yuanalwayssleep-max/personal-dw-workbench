"""入口由业务上下文决定，不能根据模型选择的子 Agent 改变。"""
from enum import StrEnum


class EntryType(StrEnum):
    QA = "data_qa"
    DESIGN = "product_design"
    OTHER = "other"


ENTRY_NAMES = {EntryType.QA: "智能问答", EntryType.DESIGN: "产品设计", EntryType.OTHER: "其他"}
DESIGN_SOURCES = ("requirement", "workbench_design")


def classify_entry(source_type, conversation_id):
    if source_type == "data_qa" or conversation_id is not None:
        return EntryType.QA
    if source_type in DESIGN_SOURCES:
        return EntryType.DESIGN
    return EntryType.OTHER
