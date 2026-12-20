"""从当前FastAPI实例取得已初始化的Agent和Checkpointer。"""
from fastapi import HTTPException, Request


def get_current_user_id(request: Request) -> str:
    """只信任认证中间件提供的稳定用户标识。缺少认证时不提供共享默认用户。"""
    value = getattr(request.state, "user_id", None)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise HTTPException(401, "请先登录")
    user_id = str(value)
    if not user_id or user_id != user_id.strip() or len(user_id) > 128 or "\x00" in user_id:
        raise HTTPException(401, "登录身份无效")
    return user_id


def get_data_qa_graph(request: Request):
    graph = getattr(request.app.state, "data_qa_graph", None)
    if graph is None:
        raise HTTPException(503, "智能问数尚未就绪")
    return graph


def get_requirement_agent(request: Request):
    agent = getattr(request.app.state, "requirement_agent", None)
    if agent is None:
        raise HTTPException(status_code=503, detail="需求分析Agent尚未就绪")
    return agent


def get_checkpointer(request: Request):
    checkpointer = getattr(request.app.state, "checkpointer", None)
    if checkpointer is None:
        raise HTTPException(status_code=503, detail="Checkpointer尚未就绪")
    return checkpointer
