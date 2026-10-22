"""Deterministic quantitative risk calculations for the paper account."""
from __future__ import annotations

import math
from collections.abc import Sequence


def rsi(prices: Sequence[float], period: int = 14) -> float | None:
    if len(prices) <= period:
        return None
    changes = [prices[i] - prices[i - 1] for i in range(1, len(prices))][-period:]
    gains = sum(max(change, 0) for change in changes) / period
    losses = sum(max(-change, 0) for change in changes) / period
    if losses == 0:
        return 100.0
    return round(100 - (100 / (1 + gains / losses)), 2)


def max_drawdown(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        if peak:
            worst = min(worst, (value - peak) / peak)
    return round(abs(worst) * 100, 2)


def sharpe(values: Sequence[float], annual_risk_free: float = 0.04) -> float | None:
    if len(values) < 3:
        return None
    returns = [(values[i] / values[i - 1]) - 1 for i in range(1, len(values)) if values[i - 1]]
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((item - mean) ** 2 for item in returns) / (len(returns) - 1)
    deviation = math.sqrt(variance)
    if deviation == 0:
        return 0.0
    return round(((mean - annual_risk_free / 252) / deviation) * math.sqrt(252), 2)


def risk_snapshot(prices: Sequence[float], position_value: float, equity: float) -> dict[str, float | None]:
    return {
        "rolling_sharpe_ratio": sharpe(prices),
        "maximum_drawdown_pct": max_drawdown(prices),
        "position_concentration_pct": round(position_value / equity * 100, 2) if equity else 0.0,
        "rsi_14": rsi(prices),
    }
