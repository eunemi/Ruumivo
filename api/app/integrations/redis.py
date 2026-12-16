"""Centralized Redis client pooling, URL credential redaction, and readiness probes."""

from __future__ import annotations

from typing import Literal

import redis
import redis.asyncio as aioredis
from redis.exceptions import RedisError
from rq import Queue, Worker
from rq.serializers import JSONSerializer

from app.core.config import Settings, redact_redis_url
from app.core.errors import QueueServiceUnavailableError
from app.core.logging import get_logger

_logger = get_logger("ruumivo.api.integrations.redis")

RedisReadinessStatus = Literal["ok", "unavailable", "unconfigured"]


def create_async_redis_client(settings: Settings) -> aioredis.Redis | None:
    """Builds a shared non-blocking Redis client pool for FastAPI readiness checks, or None if unset."""
    if not settings.is_redis_configured or not settings.redis_url:
        return None
    pool = aioredis.ConnectionPool.from_url(
        settings.redis_url,
        max_connections=settings.redis_max_connections,
        socket_connect_timeout=settings.redis_connect_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        decode_responses=False,
    )
    return aioredis.Redis(connection_pool=pool)


def create_sync_redis_client(settings: Settings) -> redis.Redis:
    """Builds a bounded synchronous Redis client for RQ queueing and worker execution."""
    if not settings.is_redis_configured or not settings.redis_url:
        raise QueueServiceUnavailableError(
            message="Redis background processing is not configured."
        )
    return redis.Redis.from_url(
        settings.redis_url,
        max_connections=settings.redis_max_connections,
        socket_connect_timeout=settings.redis_connect_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        retry_on_timeout=False,
        decode_responses=False,
    )


async def check_async_redis_readiness(
    client: aioredis.Redis | None,
    *,
    settings: Settings,
) -> tuple[RedisReadinessStatus, bool]:
    """Checks async Redis ping and whether any RQ worker is registered for the active queue."""
    if not settings.is_redis_configured or client is None:
        return "unconfigured", False

    safe_target = redact_redis_url(settings.redis_url) or "redis://unconfigured"
    try:
        pong = await client.ping()
        if not pong:
            return "unavailable", False
        worker_keys = await client.smembers(Worker.redis_workers_keys)
        worker_active = False
        queue_target = settings.resolved_job_queue_name.encode("utf-8")
        for key in worker_keys:
            queues_raw = await client.hget(key, "queues")
            if queues_raw and queue_target in queues_raw:
                worker_active = True
                break
        return "ok", worker_active
    except (RedisError, OSError, ValueError) as exc:
        _logger.warning(
            "Redis readiness check failed (target=%s, error=%s)",
            safe_target,
            type(exc).__name__,
        )
        return "unavailable", False


def create_rq_queue(sync_client: redis.Redis, settings: Settings, *, is_async: bool = True) -> Queue:
    """Returns a configured RQ Queue pinned strictly to JSON serialization (never pickle)."""
    return Queue(
        name=settings.resolved_job_queue_name,
        connection=sync_client,
        default_timeout=settings.job_default_timeout_seconds,
        is_async=is_async,
        serializer=JSONSerializer,
    )
