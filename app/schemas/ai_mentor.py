"""Structured contracts for the AI-assisted trade debrief pipeline."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TradeRiskContext(BaseModel):
    """Quantitative and execution context supplied to the CRO model."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1, max_length=32)
    side: Literal["buy", "sell"]
    order_type: Literal["market", "limit"]
    quantity: Decimal = Field(gt=0)
    requested_price: Decimal | None = Field(default=None, gt=0)
    executed_price: Decimal = Field(gt=0)
    execution_fee: Decimal = Field(ge=0)
    slippage_bps: Decimal = Field(ge=0)
    rolling_sharpe_ratio: float | None = None
    maximum_drawdown_pct: float = Field(ge=0, le=100)
    position_concentration_pct: float = Field(ge=0, le=100)
    rsi_14: float | None = Field(default=None, ge=0, le=100)
    price_history_15m: list[float] = Field(min_length=2, max_length=2_000)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        """Normalize symbols while retaining a strict bounded string."""
        return value.strip().upper()


class TradeDebrief(BaseModel):
    """Structured CRO assessment persisted after an order fill."""

    model_config = ConfigDict(extra="forbid")

    risk_rating: int = Field(ge=1, le=10)
    primary_mistake: str | None = Field(default=None, max_length=500)
    key_insight: str = Field(min_length=1, max_length=2_000)
    actionable_alternative: str = Field(min_length=1, max_length=2_000)


class TradeDebriefRequest(BaseModel):
    """Input envelope used when enqueueing a debrief generation task."""

    model_config = ConfigDict(extra="forbid")

    trade_id: int = Field(gt=0)
    context: TradeRiskContext


class TradeDebriefRecord(TradeDebrief):
    """Persisted debrief response with processing metadata."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    trade_id: int = Field(gt=0)
    model_name: str = Field(min_length=1, max_length=100)
    generated_at: str
