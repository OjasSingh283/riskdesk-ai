"""Atomic paper-trade execution and pending-limit matching."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import Account, Order, OrderSide, OrderStatus, OrderType, Position, TradeHistory
from app.schemas.api import OrderRequest


class ExecutionError(Exception):
    """Raised when a paper order cannot be safely executed."""


def simulated_fill_price(side: OrderSide, market_price: float) -> tuple[Decimal, Decimal]:
    """Apply the configured spread and slippage to a market quote."""
    price = Decimal(str(market_price))
    direction = Decimal("1") if side == OrderSide.BUY else Decimal("-1")
    spread = Decimal(str(settings.default_spread_bps)) / Decimal("10000")
    slippage = Decimal(str(settings.default_slippage_factor))
    return price * (Decimal("1") + direction * (spread + slippage)), (spread + slippage) * Decimal("10000")


def limit_is_marketable(side: OrderSide, fill_price: Decimal, limit_price: Decimal | None) -> bool:
    """Return whether a simulated fill satisfies a limit order."""
    if limit_price is None:
        return True
    return fill_price <= limit_price if side == OrderSide.BUY else fill_price >= limit_price


async def _apply_fill(session: AsyncSession, order: Order, account: Account, fill_price: Decimal, slippage_bps: Decimal) -> None:
    """Apply cash, position, order, and trade updates in the caller's transaction."""
    quantity = order.quantity
    notional = fill_price * quantity
    fee = notional * Decimal(str(settings.default_fee_rate))
    position = (
        await session.execute(
            select(Position)
            .where(Position.account_id == account.id, Position.symbol == order.symbol)
            .with_for_update()
        )
    ).scalar_one_or_none()

    if order.side == OrderSide.BUY:
        if account.cash_balance < notional + fee:
            order.status = OrderStatus.REJECTED
            order.rejection_reason = "Not enough available cash when the order reached its limit."
            order.filled_quantity = Decimal("0")
            order.executed_price = None
            order.fee_amount = Decimal("0")
            return
        if position is None:
            position = Position(
                account_id=account.id,
                symbol=order.symbol,
                asset_class=order.asset_class,
                quantity=Decimal("0"),
                average_entry_price=Decimal("0"),
            )
            session.add(position)
            await session.flush()
        total_cost = position.average_entry_price * position.quantity + notional
        position.quantity += quantity
        position.average_entry_price = total_cost / position.quantity
        position.stop_loss = order.stop_loss
        position.take_profit = order.take_profit
        account.cash_balance -= notional + fee
    else:
        if position is None or position.quantity < quantity:
            order.status = OrderStatus.REJECTED
            order.rejection_reason = "Not enough position quantity when the order reached its limit."
            order.filled_quantity = Decimal("0")
            order.executed_price = None
            order.fee_amount = Decimal("0")
            return
        position.quantity -= quantity
        position.realized_pnl += (fill_price - position.average_entry_price) * quantity - fee
        account.cash_balance += notional - fee

    order.status = OrderStatus.FILLED
    order.filled_quantity = quantity
    order.executed_price = fill_price
    order.fee_amount = fee
    order.filled_at = datetime.now(timezone.utc)
    session.add(
        TradeHistory(
            account_id=account.id,
            order_id=order.id,
            symbol=order.symbol,
            asset_class=order.asset_class,
            side=order.side,
            quantity=quantity,
            executed_price=fill_price,
            gross_notional=notional,
            fee_amount=fee,
            slippage_bps=slippage_bps,
        )
    )


async def execute_order(session: AsyncSession, account_id: int, request: OrderRequest, market_price: float) -> Order:
    """Create and atomically execute or queue a paper order."""
    account = (await session.execute(select(Account).where(Account.id == account_id).with_for_update())).scalar_one()
    symbol = request.symbol.upper()
    fill_price, slippage_bps = simulated_fill_price(request.side, market_price)
    order = Order(
        account_id=account_id,
        symbol=symbol,
        asset_class=request.asset_class,
        side=request.side,
        order_type=request.order_type,
        status=OrderStatus.FILLED,
        quantity=request.quantity,
        limit_price=request.limit_price,
        stop_loss=request.stop_loss,
        take_profit=request.take_profit,
        filled_quantity=request.quantity,
        executed_price=fill_price,
        fee_amount=Decimal("0"),
        filled_at=datetime.now(timezone.utc),
    )
    if request.order_type == OrderType.LIMIT and not limit_is_marketable(request.side, fill_price, request.limit_price):
        if request.side == OrderSide.BUY:
            reserved = fill_price * request.quantity * (Decimal("1") + Decimal(str(settings.default_fee_rate)))
            if account.cash_balance < reserved:
                raise ExecutionError("Not enough available cash to reserve this pending buy order.")
        order.status = OrderStatus.PENDING
        order.filled_quantity = Decimal("0")
        order.executed_price = None
        order.fee_amount = Decimal("0")
        order.filled_at = None
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order

    session.add(order)
    await session.flush()
    await _apply_fill(session, order, account, fill_price, slippage_bps)
    if order.status == OrderStatus.REJECTED:
        await session.commit()
        await session.refresh(order)
        raise ExecutionError(order.rejection_reason or "Order was rejected.")
    await session.commit()
    await session.refresh(order)
    return order


async def fill_pending_order(session: AsyncSession, order_id: int, market_price: float) -> Order | None:
    """Attempt one pending limit order under an order and account row lock."""
    order = (
        await session.execute(select(Order).where(Order.id == order_id).with_for_update())
    ).scalar_one_or_none()
    if order is None or order.status != OrderStatus.PENDING or order.limit_price is None:
        return None
    fill_price, slippage_bps = simulated_fill_price(order.side, market_price)
    if not limit_is_marketable(order.side, fill_price, order.limit_price):
        return None
    account = (await session.execute(select(Account).where(Account.id == order.account_id).with_for_update())).scalar_one()
    await _apply_fill(session, order, account, fill_price, slippage_bps)
    await session.commit()
    await session.refresh(order)
    return order
