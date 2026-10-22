"""SQLAlchemy models for RiskDesk AI."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class AssetClass(StrEnum):
    CRYPTO = "crypto"
    EQUITY = "equity"
    FOREX = "forex"
    COMMODITY = "commodity"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(StrEnum):
    PENDING = "pending"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.current_timestamp())
    account: Mapped[Account] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("100000"))
    user: Mapped[User] = relationship(back_populates="account")
    orders: Mapped[list[Order]] = relationship(back_populates="account", cascade="all, delete-orphan")
    positions: Mapped[list[Position]] = relationship(back_populates="account", cascade="all, delete-orphan")
    trades: Mapped[list[TradeHistory]] = relationship(back_populates="account", cascade="all, delete-orphan")
    equity_snapshots: Mapped[list[EquitySnapshot]] = relationship(back_populates="account", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("cash_balance >= 0", name="ck_cash_non_negative"),)


class Instrument(Base):
    __tablename__ = "instruments"
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    asset_class: Mapped[AssetClass] = mapped_column(Enum(AssetClass, native_enum=False, length=16))
    quote_currency: Mapped[str] = mapped_column(String(8), default="USD")
    data_symbol: Mapped[str] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    asset_class: Mapped[AssetClass] = mapped_column(Enum(AssetClass, native_enum=False, length=16))
    side: Mapped[OrderSide] = mapped_column(Enum(OrderSide, native_enum=False, length=8))
    order_type: Mapped[OrderType] = mapped_column(Enum(OrderType, native_enum=False, length=8))
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, native_enum=False, length=10), default=OrderStatus.PENDING)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    limit_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    filled_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0"))
    executed_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0"))
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.current_timestamp())
    filled_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    account: Mapped[Account] = relationship(back_populates="orders")
    trade: Mapped[TradeHistory | None] = relationship(back_populates="order", uselist=False)
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_qty_positive"), Index("ix_order_account_status", "account_id", "status"))


class Position(Base):
    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    symbol: Mapped[str] = mapped_column(String(32))
    asset_class: Mapped[AssetClass] = mapped_column(Enum(AssetClass, native_enum=False, length=16))
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0"))
    average_entry_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0"))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0"))
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    account: Mapped[Account] = relationship(back_populates="positions")
    __table_args__ = (UniqueConstraint("account_id", "symbol", name="uq_position_account_symbol"), CheckConstraint("quantity >= 0", name="ck_position_qty_non_negative"))


class TradeHistory(Base):
    __tablename__ = "trade_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), unique=True)
    symbol: Mapped[str] = mapped_column(String(32))
    asset_class: Mapped[AssetClass] = mapped_column(Enum(AssetClass, native_enum=False, length=16))
    side: Mapped[OrderSide] = mapped_column(Enum(OrderSide, native_enum=False, length=8))
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    executed_price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    gross_notional: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0"))
    risk_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_debrief: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.current_timestamp())
    account: Mapped[Account] = relationship(back_populates="trades")
    order: Mapped[Order] = relationship(back_populates="trade")


class MarketCandle(Base):
    __tablename__ = "market_candles"
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval_start: Mapped[datetime] = mapped_column(DateTime(), nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="local")
    __table_args__ = (UniqueConstraint("symbol", "interval_start", name="uq_market_candle_symbol_interval"), Index("ix_market_candles_symbol_time", "symbol", "interval_start"))


class EquitySnapshot(Base):
    __tablename__ = "equity_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(), nullable=False, server_default=func.current_timestamp())
    equity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    account: Mapped[Account] = relationship(back_populates="equity_snapshots")
    __table_args__ = (Index("ix_equity_snapshots_account_time", "account_id", "recorded_at"),)
