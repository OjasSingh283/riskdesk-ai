"""Market data ingestion and in-process WebSocket broadcasting."""
from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
import json
import random
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

DEFAULT_PRICES: dict[str, float] = {
    "BTCUSD": 65_000.0,
    "ETHUSD": 3_400.0,
    "AAPL": 220.0,
    "EURUSD": 1.08,
    "GC": 2_650.0,
}
CRYPTO_STREAMS = {"BTCUSD": "btcusdt", "ETHUSD": "ethusdt"}


@dataclass(frozen=True, slots=True)
class PriceTick:
    """Normalized market tick delivered to API WebSocket clients."""

    symbol: str
    price: float
    timestamp: int
    source: str

    def as_dict(self) -> dict[str, str | float | int]:
        return {
            "symbol": self.symbol,
            "price": self.price,
            "timestamp": self.timestamp,
            "updated_at": datetime.fromtimestamp(self.timestamp, tz=timezone.utc).isoformat(),
            "source": self.source,
        }


class MarketDataService:
    """Maintain current prices, short history, and subscribers for browser clients."""

    def __init__(self) -> None:
        self.prices = dict(DEFAULT_PRICES)
        self.updated_at: dict[str, str] = {}
        self.history: dict[str, deque[tuple[int, float]]] = defaultdict(lambda: deque(maxlen=900))
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._started = False
        for symbol, price in self.prices.items():
            self._record(symbol, price, "seed")

    async def start(self) -> None:
        """Start the public stream and local fallback producer once per process."""
        if self._started:
            return
        self._started = True
        self._spawn(self._binance_stream())
        self._spawn(self._fallback_stream())

    async def stop(self) -> None:
        """Stop ingestion tasks and release subscriber queues."""
        self._started = False
        tasks = tuple(self._tasks)
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._subscribers.clear()

    def _spawn(self, coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _record(self, symbol: str, price: float, source: str) -> PriceTick:
        normalized = symbol.upper()
        now = int(time.time())
        value = max(0.00000001, float(price))
        self.prices[normalized] = value
        self.updated_at[normalized] = datetime.now(timezone.utc).isoformat()
        self.history[normalized].append((now, value))
        tick = PriceTick(normalized, value, now, source)
        payload = tick.as_dict()
        for queue in tuple(self._subscribers):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(payload)
        return tick

    async def _binance_stream(self) -> None:
        """Consume Binance public trades and reconnect with backoff if unavailable."""
        try:
            from websockets.asyncio.client import connect
        except ImportError:
            return
        streams = "/".join(f"{stream}@trade" for stream in CRYPTO_STREAMS.values())
        url = f"wss://stream.binance.com:9443/stream?streams={streams}"
        delay = 1.0
        while self._started:
            try:
                async with connect(url, ping_interval=20, ping_timeout=20, close_timeout=5) as socket:
                    delay = 1.0
                    async for raw_message in socket:
                        payload = json.loads(raw_message)
                        data = payload.get("data", payload)
                        stream_symbol = str(data.get("s", "")).upper()
                        symbol = next((key for key, value in CRYPTO_STREAMS.items() if value.lower() == stream_symbol.lower()), None)
                        if symbol and data.get("p") is not None:
                            self._record(symbol, float(data["p"]), "binance")
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)

    async def _fallback_stream(self) -> None:
        """Update non-crypto symbols locally and keep crypto quotes alive offline."""
        while self._started:
            for symbol, current in tuple(self.prices.items()):
                is_crypto = symbol in CRYPTO_STREAMS
                last_update = self.updated_at.get(symbol, "")
                stale = True
                if last_update:
                    try:
                        stale = time.time() - datetime.fromisoformat(last_update).timestamp() > 8
                    except ValueError:
                        pass
                if not is_crypto or stale:
                    volatility = 0.0007 if is_crypto else 0.001
                    self._record(symbol, current * (1 + random.uniform(-volatility, volatility)), "fallback")
            await asyncio.sleep(2)

    async def price(self, symbol: str, data_symbol: str | None = None) -> float:
        """Return a current quote, refreshing crypto via REST when no stream is available."""
        key = symbol.upper()
        if key in CRYPTO_STREAMS and (not self._started or time.time() - self.history[key][-1][0] > 5):
            pair = data_symbol or f"{key[:-3]}USDT"
            try:
                async with httpx.AsyncClient(timeout=3) as client:
                    response = await client.get("https://api.binance.com/api/v3/ticker/price", params={"symbol": pair})
                    response.raise_for_status()
                    self._record(key, float(response.json()["price"]), "binance-rest")
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                pass
        return self.prices.get(key, DEFAULT_PRICES.get(key, 100.0))

    async def snapshot(self, symbols: list[str]) -> dict[str, dict[str, float | str]]:
        """Return current prices for selected symbols."""
        result: dict[str, dict[str, float | str]] = {}
        for symbol in symbols:
            key = symbol.upper()
            result[key] = {"price": await self.price(key), "updated_at": self.updated_at.get(key, "")}
        return result

    def history_prices(self, symbol: str, seconds: int = 900) -> list[float]:
        """Return recent prices for analytics and AI context."""
        cutoff = int(time.time()) - seconds
        return [price for timestamp, price in self.history[symbol.upper()] if timestamp >= cutoff]

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[dict[str, Any]]]:
        """Register a bounded subscriber queue for a WebSocket connection."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)


market_data = MarketDataService()
