from langchain_deepseek import ChatDeepSeek

from core import settings


def build_deepseek_model() -> ChatDeepSeek:
    """Share the model configuration between the agent and connection check."""
    if not settings.DEEPSEEK_API_KEY:
        raise ValueError("请在本地 .env 中配置 DEEPSEEK_API_KEY")
    return ChatDeepSeek(
        api_key=settings.DEEPSEEK_API_KEY,
        model="deepseek-flash",
        temperature=0,
        streaming=True,
        timeout=60,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
    )
