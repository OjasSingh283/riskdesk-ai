"""RiskDesk worker service.

A separate process from the API. It subscribes to order events on Redis
pub/sub (published by the API's event bus), records metrics, publishes a
heartbeat, and serves /health and /metrics over a small HTTP endpoint so
orchestrators and monitoring can probe it independently of the API.

Run:  python -m app.worker
Env:  REDIS_URL (default redis://127.0.0.1:6379/0)
      WORKER_HEALTH_PORT (default 9100)
      WORKER_CHANNEL (default riskdesk.orders)
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from app.services.monitoring import Metrics, get_logger

logger = get_logger("riskdesk.worker")
metrics = Metrics()


def parse_event(raw: str | bytes) -> dict[str, Any] | None:
    """Parse one pub/sub payload; return None for malformed messages."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def handle_event(payload: dict[str, Any]) -> None:
    metrics.increment("riskdesk_worker_events_total")
    status = str(payload.get("status", "unknown")).lower()
    metrics.increment(f"riskdesk_worker_events_{status}_total")
    logger.info("order event received", extra={"extra_fields": {"event": payload}})


async def _health_server(port: int) -> asyncio.Server:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await asyncio.wait_for(reader.readline(), timeout=5)
            path = request.decode("utf-8", "replace").split(" ")[1] if b" " in request else "/"
            if path.startswith("/metrics"):
                body = metrics.render_prometheus().encode()
                content_type = "text/plain; version=0.0.4"
            elif path.startswith("/health"):
                body = json.dumps({"status": "ok", "service": "riskdesk-worker"}).encode()
                content_type = "application/json"
            else:
                body = b"not found"
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 9\r\n\r\n" + body)
                await writer.drain()
                return
            header = (
                "HTTP/1.1 200 OK\r\n"
                f"Content-Type: {content_type}\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode()
            writer.write(header + body)
            await writer.drain()
        except Exception:  # probe connections are best-effort
            pass
        finally:
            writer.close()

    return await asyncio.start_server(handle, "0.0.0.0", port)


async def run() -> None:
    redis_url = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
    channel = os.environ.get("WORKER_CHANNEL", "riskdesk.orders")
    port = int(os.environ.get("WORKER_HEALTH_PORT", "9100"))

    from redis.asyncio import Redis

    server = await _health_server(port)
    redis = Redis.from_url(redis_url, decode_responses=True)
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    logger.info(
        "worker started",
        extra={"extra_fields": {"channel": channel, "health_port": port}},
    )

    async def heartbeat() -> None:
        while True:
            metrics.increment("riskdesk_worker_heartbeats_total")
            await redis.publish(
                "riskdesk.worker.heartbeat",
                json.dumps({"service": "riskdesk-worker", "status": "ok"}),
            )
            await asyncio.sleep(15)

    heartbeat_task = asyncio.create_task(heartbeat())
    try:
        async for message in pubsub.listen():
            if message.get("type") != "message":
                continue
            payload = parse_event(message.get("data", ""))
            if payload is None:
                metrics.increment("riskdesk_worker_events_malformed_total")
                logger.warning("malformed event dropped")
                continue
            handle_event(payload)
    finally:
        heartbeat_task.cancel()
        await pubsub.unsubscribe(channel)
        await redis.close()
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    asyncio.run(run())
