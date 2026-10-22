"""API request and response schemas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db.models import AssetClass, OrderSide, OrderStatus, OrderType


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    model_config = ConfigDict(from_attributes=True)


class InstrumentOut(BaseModel):
    symbol: str
    name: str
    asset_class: AssetClass
    quote_currency: str
    data_symbol: str
    model_config = ConfigDict(from_attributes=True)


class OrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    asset_class: AssetClass = AssetClass.CRYPTO
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    quantity: Decimal = Field(gt=0)
    limit_price: Decimal | None = Field(default=None, gt=0)
    stop_loss: Decimal | None = Field(default=None, gt=0)
    take_profit: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_prices(self) -> "OrderRequest":
        if self.order_type == OrderType.LIMIT and self.limit_price is None:
            raise ValueError("A limit price is required for limit orders.")
        if self.stop_loss is not None and self.take_profit is not None:
            if self.side == OrderSide.BUY and self.stop_loss >= self.take_profit:
                raise ValueError("For a buy, stop loss must be below take profit.")
            if self.side == OrderSide.SELL and self.stop_loss <= self.take_profit:
                raise ValueError("For a sell, stop loss must be above take profit.")
        return self


class OrderOut(BaseModel):
    id: int
    symbol: str
    asset_class: AssetClass
    side: OrderSide
    order_type: OrderType
    status: OrderStatus
    quantity: Decimal
    filled_quantity: Decimal
    limit_price: Decimal | None
    stop_loss: Decimal | None
    take_profit: Decimal | None
    executed_price: Decimal | None
    fee_amount: Decimal
    rejection_reason: str | None
    created_at: datetime | None = None
    filled_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class PositionOut(BaseModel):
    symbol: str
    asset_class: AssetClass
    quantity: Decimal
    average_entry_price: Decimal
    realized_pnl: Decimal
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    market_price: float | None = None
    market_value: float | None = None
    unrealized_pnl: float | None = None
    model_config = ConfigDict(from_attributes=True)


class AccountOut(BaseModel):
    cash_balance: Decimal
    equity: float
    positions: list[PositionOut]


class RiskMetricsOut(BaseModel):
    rolling_sharpe_ratio: float | None
    maximum_drawdown_pct: float
    position_concentration_pct: float
    rsi_14: float | None


class CandleOut(BaseModel):
    symbol: str
    interval_start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    source: str
    model_config = ConfigDict(from_attributes=True)


class EquityPointOut(BaseModel):
    recorded_at: datetime
    equity: Decimal
    cash_balance: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    model_config = ConfigDict(from_attributes=True)


class DebriefOut(BaseModel):
    trade_id: int
    risk_rating: int
    primary_mistake: str | None
    key_insight: str
    actionable_alternative: str
    model_name: str
    generated_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class TradeOut(BaseModel):
    id: int
    order_id: int
    symbol: str
    side: OrderSide
    quantity: Decimal
    executed_price: Decimal
    gross_notional: Decimal
    fee_amount: Decimal
    slippage_bps: Decimal
    risk_snapshot: dict[str, Any] | None
    ai_debrief: dict[str, Any] | None
    executed_at: datetime
    model_config = ConfigDict(from_attributes=True)
