"""只接管显式的 /code_agent 指令，使用当前登录身份提交业务命令。"""
from collections.abc import Awaitable, Callable
import json

from ...agent_engine import AgentInput, AgentNode


def code_node(command: Callable[[str, str], Awaitable[dict]]) -> AgentNode:
    async def reply(state: AgentInput) -> str:
        user_id = state.get("user_id")
        if not user_id:
            raise ValueError("缺少登录身份")
        result = await command(user_id, state["question"])
        return json.dumps(result, ensure_ascii=False)

    return AgentNode("code_agent", lambda state: state["question"].startswith("/code_agent "), reply)


def advice_node(model) -> AgentNode:
    """代码咨询仅提供文本建议，不持有任务服务、仓库或沙箱。"""
    async def reply(state: AgentInput) -> str:
        response = await model.ainvoke([
            {"role": "system", "content": "你是代码审查与开发顾问。仅依据给定材料给出具体实现、示例或审查结果。"
             "没有仓库或沙箱访问权限，不能声称已执行、修改或测试。"},
            *state["history"], {"role": "user", "content": state["question"]},
        ])
        return response.text

    return AgentNode("code_advice", lambda _: False, reply)
