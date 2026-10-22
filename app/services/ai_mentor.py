"""Friendly, safety-focused trade debrief generation."""
from __future__ import annotations

from datetime import datetime, timezone

from app.schemas.ai_mentor import TradeDebrief


def generate_debrief(symbol: str, side: str, snapshot: dict[str, float | None], notional: float) -> TradeDebrief:
    concentration = float(snapshot.get("position_concentration_pct") or 0)
    drawdown = float(snapshot.get("maximum_drawdown_pct") or 0)
    rsi_value = snapshot.get("rsi_14")
    warnings: list[str] = []
    if concentration > 25:
        warnings.append("the position is concentrated relative to account equity")
    if drawdown > 10:
        warnings.append("the account has experienced a meaningful drawdown")
    if rsi_value is not None and ((side == "buy" and rsi_value > 70) or (side == "sell" and rsi_value < 30)):
        warnings.append(f"RSI is {rsi_value:.1f}, which can indicate a stretched entry")
    rating = min(10, 3 + len(warnings) * 2)
    mistake = "; ".join(warnings) if warnings else None
    insight = f"Your {side} of {symbol} used approximately ${notional:,.2f}. "
    insight += "The current risk snapshot is within the starter guardrails." if not warnings else "The risk snapshot suggests slowing down and checking size before adding exposure."
    if rsi_value is not None:
        insight += f" RSI-14 is {rsi_value:.1f}."
    alternative = "Keep single-position concentration below 25%, define a stop before entry, and review the trade after the next market move."
    return TradeDebrief(risk_rating=rating, primary_mistake=mistake, key_insight=insight, actionable_alternative=alternative)


def debrief_payload(trade_id: int, debrief: TradeDebrief, model_name: str = "local-riskdesk") -> dict[str, object]:
    """Create a JSON-safe persisted debrief record."""
    return {
        "trade_id": trade_id,
        **debrief.model_dump(),
        "model_name": model_name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
