import platform
import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SeedUser(BaseModel):
    user_id: str
    username: str
    password: str
    tenant_id: str = "default"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    app_name: str = "Document Chatbot"
    api_prefix: str = "/api"
    debug: bool = False

    jwt_secret_key: str = Field(default="change-me-in-production", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    redis_url: str = Field(default="redis://redis:6379/0", alias="REDIS_URL")
    cors_origins: str = Field(default="http://localhost:8000,http://127.0.0.1:8000", alias="CORS_ORIGINS")

    llm_provider: str = Field(default="openai", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-4.1-mini", alias="LLM_MODEL")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_base_url: str | None = Field(default=None, alias="OPENAI_BASE_URL")
    openai_embedding_model: str = Field(default="text-embedding-3-small", alias="OPENAI_EMBEDDING_MODEL")

    embedding_provider: str = Field(default="huggingface", alias="EMBEDDING_PROVIDER")
    embedding_model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        alias="EMBEDDING_MODEL_NAME",
    )

    retriever_k: int = 4
    chunk_size_tokens: int = 600
    chunk_overlap_tokens: int = 90
    chat_history_window: int = 6
    history_ttl_seconds: int = 60 * 60 * 24 * 7
    ws_channel_prefix: str = "ws-events"
    task_dispatch_mode: str | None = Field(default=None, alias="TASK_DISPATCH_MODE")

    seed_users_json: str = Field(
        default='[{"user_id":"demo-user","username":"demo@example.com","password":"ChangeMe123!","tenant_id":"default"}]',
        alias="SEED_USERS_JSON",
    )

    @field_validator("debug", mode="before")
    @classmethod
    def normalize_debug(cls, value):
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value

    @property
    def project_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    @property
    def storage_root(self) -> Path:
        return self.project_root / "storage"

    @property
    def docs_root(self) -> Path:
        return self.storage_root / "docs"

    @property
    def index_root(self) -> Path:
        return self.storage_root / "indexes"

    @property
    def parsed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def seed_users(self) -> list[SeedUser]:
        return [SeedUser.model_validate(item) for item in json.loads(self.seed_users_json)]

    @property
    def resolved_task_dispatch_mode(self) -> str:
        if self.task_dispatch_mode:
            return self.task_dispatch_mode.lower()
        return "background" if platform.system() == "Windows" else "celery"

    @property
    def resolved_llm_provider(self) -> str:
        return self.llm_provider.lower().strip()

    @property
    def resolved_embedding_provider(self) -> str:
        return self.embedding_provider.lower().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
