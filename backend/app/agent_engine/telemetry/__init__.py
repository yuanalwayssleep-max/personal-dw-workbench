"""只传递业务标识，不接收对话、提示词、模型原始响应或工具参数。"""
from .context import bind_recorder, current_entry_type, recorded_background, source

__all__ = ["bind_recorder", "current_entry_type", "recorded_background", "source"]
