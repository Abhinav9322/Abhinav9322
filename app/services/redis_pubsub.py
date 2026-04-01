import json
from functools import lru_cache

from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from app.core.config import get_settings


class RedisEventPublisher:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.redis = Redis.from_url(self.settings.redis_url, decode_responses=True)

    def publish_json(self, channel: str, payload: dict) -> None:
        self.redis.publish(channel, json.dumps(payload))


@lru_cache
def get_async_redis() -> AsyncRedis:
    settings = get_settings()
    return AsyncRedis.from_url(settings.redis_url, decode_responses=True)

