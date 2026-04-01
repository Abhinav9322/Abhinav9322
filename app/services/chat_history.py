import json

from redis import Redis

from app.core.config import get_settings


class RedisChatHistory:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.redis = Redis.from_url(self.settings.redis_url, decode_responses=True)

    def _key(self, tenant_id: str, user_id: str) -> str:
        return f"chat-history:{tenant_id}:{user_id}"

    def append_message(self, tenant_id: str, user_id: str, role: str, content: str) -> None:
        payload = json.dumps({"role": role, "content": content})
        key = self._key(tenant_id, user_id)
        self.redis.rpush(key, payload)
        self.redis.expire(key, self.settings.history_ttl_seconds)

    def get_recent_messages(self, tenant_id: str, user_id: str, limit: int) -> list[dict[str, str]]:
        key = self._key(tenant_id, user_id)
        messages = self.redis.lrange(key, -limit, -1)
        return [json.loads(message) for message in messages]

