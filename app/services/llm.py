from functools import lru_cache

from langchain_openai import ChatOpenAI

from app.core.config import get_settings


@lru_cache
def get_chat_model() -> ChatOpenAI:
    settings = get_settings()
    if settings.resolved_llm_provider != "openai":
        raise ValueError("Chat model is disabled because LLM_PROVIDER is not set to openai.")

    if not settings.openai_api_key:
        raise ValueError("OPENAI_API_KEY is required to generate answers.")

    kwargs = {
        "model": settings.llm_model,
        "api_key": settings.openai_api_key,
        "temperature": 0,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return ChatOpenAI(**kwargs)
