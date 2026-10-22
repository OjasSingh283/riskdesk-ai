"""Optional Redis event publishing for multi-worker deployments."""
from __future__ import annotations
import json
from typing import Any
from app.core.config import settings

class EventBus:
    def __init__(self) -> None:
        self._redis: Any = None
    async def connect(self) -> None:
        if not settings.redis_enabled:
            return
        try:
            from redis.asyncio import Redis
            self._redis = Redis.from_url(settings.redis_url, decode_responses=True)
            await self._redis.ping()
        except Exception:
            self._redis = None
    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.close()
            self._redis = None
    async def publish(self, channel: str, payload: dict[str, Any]) -> None:
        if self._redis is not None:
            await self._redis.publish(channel, json.dumps(payload, default=str))

event_bus = EventBus()
