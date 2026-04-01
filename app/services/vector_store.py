from functools import lru_cache
from pathlib import Path

from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings

from app.core.config import get_settings


@lru_cache
def get_embeddings():
    settings = get_settings()
    provider = settings.resolved_embedding_provider

    if provider == "keyword":
        raise ValueError("Vector embeddings are disabled because EMBEDDING_PROVIDER is set to keyword.")

    if provider == "openai":
        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai.")
        kwargs = {"api_key": settings.openai_api_key}
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        return OpenAIEmbeddings(model=settings.openai_embedding_model, **kwargs)

    if provider == "huggingface":
        return HuggingFaceEmbeddings(model_name=settings.embedding_model_name)

    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def build_vector_store(documents: list, index_path: Path) -> None:
    index_path.mkdir(parents=True, exist_ok=True)
    vector_store = FAISS.from_documents(documents, get_embeddings())
    vector_store.save_local(str(index_path))


def load_vector_store(tenant_id: str, user_id: str) -> FAISS:
    settings = get_settings()
    index_path = settings.index_root / tenant_id / user_id
    if not index_path.exists():
        raise FileNotFoundError(f"Missing vector store at {index_path}")
    return FAISS.load_local(
        str(index_path),
        get_embeddings(),
        allow_dangerous_deserialization=True,
    )
