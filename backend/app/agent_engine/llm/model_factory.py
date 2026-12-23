"""使用应用级 HTTP 连接池为各业务 Agent 创建共享对话模型。"""

from langchain_openai import ChatOpenAI


def create_chat_model(*, settings, http_client, http_async_client) -> ChatOpenAI:
    if not settings.deepseek_api_key or not settings.deepseek_api_key.get_secret_value().strip():
        raise ValueError("请提供模型 API 密钥")
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key.get_secret_value(),
        base_url=settings.deepseek_base_url,
        extra_body={"thinking": {"type": settings.deepseek_thinking}},
        temperature=0.2,
        timeout=60,
        max_retries=2,
        http_client=http_client,
        http_async_client=http_async_client,
    )
