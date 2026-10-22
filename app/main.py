"""RiskDesk AI FastAPI application."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.security import create_session, hash_password, login_allowed, read_session, verify_password
from app.db.database import AsyncSessionFactory, dispose_engine, engine, get_db_session
from app.db.schema_compat import upgrade_existing_schema
from app.db.models import Account, AssetClass, Base, EquitySnapshot, Instrument, MarketCandle, Order, OrderSide, OrderStatus, OrderType, Position, User
from app.schemas.api import (
    AccountOut,
    CandleOut,
    Credentials,
    DebriefOut,
    EquityPointOut,
    InstrumentOut,
    OrderOut,
    OrderRequest,
    PositionOut,
    RiskMetricsOut,
    TradeOut,
    UserOut,
)
from app.services.ai_mentor import debrief_payload
from app.services.ai_provider import AIProvider, get_ai_provider
from app.services.analytics import risk_snapshot
from app.services.execution import ExecutionError, execute_order, fill_pending_order
from app.services.events import event_bus
from app.services.market_data import market_data
from datetime import datetime, timezone
from decimal import Decimal


STARTER_INSTRUMENTS = (
    ("BTCUSD", "Bitcoin / US Dollar", AssetClass.CRYPTO, "BTCUSDT"),
    ("ETHUSD", "Ethereum / US Dollar", AssetClass.CRYPTO, "ETHUSDT"),
    ("AAPL", "Apple Inc.", AssetClass.EQUITY, "AAPL"),
    ("EURUSD", "Euro / US Dollar", AssetClass.FOREX, "EURUSD"),
    ("GC", "Gold", AssetClass.COMMODITY, "GC"),
)


async def initialize_database() -> None:
    """Create local development tables and seed instruments idempotently."""
    async with engine.begin() as connection:
        await connection.run_sync(upgrade_existing_schema)
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSessionFactory() as session:
        existing_symbols = set((await session.execute(select(Instrument.symbol))).scalars())
        for symbol, name, asset_class, data_symbol in STARTER_INSTRUMENTS:
            if symbol not in existing_symbols:
                session.add(Instrument(symbol=symbol, name=name, asset_class=asset_class, data_symbol=data_symbol))
        await session.commit()


async def persist_market_and_equity() -> None:
    """Persist one-minute candles and account equity snapshots for history charts."""
    while True:
        try:
            now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
            async with AsyncSessionFactory() as session:
                symbols = list((await session.execute(select(Instrument.symbol))).scalars())
                for symbol in symbols:
                    price = Decimal(str(await market_data.price(symbol)))
                    candle = (await session.execute(select(MarketCandle).where(MarketCandle.symbol == symbol, MarketCandle.interval_start == now))).scalar_one_or_none()
                    if candle is None:
                        session.add(MarketCandle(symbol=symbol, interval_start=now, open=price, high=price, low=price, close=price, volume=Decimal("0"), source="stream"))
                    else:
                        candle.high = max(candle.high, price); candle.low = min(candle.low, price); candle.close = price
                accounts = list((await session.execute(select(Account))).scalars())
                for account in accounts:
                    view = await account_payload(session, account)
                    total_realized = sum(float(position.realized_pnl) for position in view.positions)
                    total_unrealized = sum(float(position.unrealized_pnl or 0) for position in view.positions)
                    session.add(EquitySnapshot(account_id=account.id, equity=Decimal(str(view.equity)), cash_balance=account.cash_balance, unrealized_pnl=Decimal(str(total_unrealized)), realized_pnl=Decimal(str(total_realized))))
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(10)


async def monitor_risk_exits() -> None:
    """Create automatic paper exits when position stops or targets are crossed."""
    while True:
        try:
            async with AsyncSessionFactory() as session:
                positions = list((await session.execute(select(Position).where(Position.quantity > 0))).scalars())
                for position in positions:
                    if position.stop_loss is None and position.take_profit is None:
                        continue
                    price = await market_data.price(position.symbol)
                    stop_hit = position.stop_loss is not None and price <= float(position.stop_loss)
                    target_hit = position.take_profit is not None and price >= float(position.take_profit)
                    if not (stop_hit or target_hit):
                        continue
                    account = (await session.execute(select(Account).where(Account.id == position.account_id).with_for_update())).scalar_one()
                    instrument = (await session.execute(select(Instrument).where(Instrument.symbol == position.symbol))).scalar_one()
                    request = OrderRequest(symbol=position.symbol, asset_class=instrument.asset_class, side=OrderSide.SELL, order_type=OrderType.MARKET, quantity=position.quantity)
                    try:
                        order = await execute_order(session, account.id, request, price)
                        await session.refresh(order, ["trade"])
                        await persist_trade_risk(session, order, account)
                    except ExecutionError:
                        await session.rollback()
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(2)
        await asyncio.sleep(2)


async def match_pending_orders() -> None:
    """Continuously fill eligible limit orders using the latest market quote."""
    while True:
        try:
            async with AsyncSessionFactory() as session:
                pending = list((await session.execute(select(Order).where(Order.status == OrderStatus.PENDING))).scalars())
                for order in pending:
                    price = await market_data.price(order.symbol)
                    filled = await fill_pending_order(session, order.id, price)
                    if filled is not None and filled.status == OrderStatus.FILLED:
                        account = await account_for_user(session, (await session.execute(select(Account.user_id).where(Account.id == filled.account_id))).scalar_one())
                        await session.refresh(filled, ["trade"])
                        await persist_trade_risk(session, filled, account)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(2)
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await initialize_database()
    await market_data.start()
    await event_bus.connect()
    matcher = asyncio.create_task(match_pending_orders())
    exit_monitor = asyncio.create_task(monitor_risk_exits())
    history_writer = asyncio.create_task(persist_market_and_equity())
    try:
        yield
    finally:
        matcher.cancel()
        exit_monitor.cancel()
        history_writer.cancel()
        await asyncio.gather(matcher, exit_monitor, history_writer, return_exceptions=True)
        await market_data.stop()
        await event_bus.close()
        await dispose_engine()


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(OperationalError)
async def database_error_handler(_: Request, __: OperationalError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Database unavailable. Check the riskdesk MySQL configuration."})


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_error_handler(_: Request, __: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "RiskDesk could not complete the database request."})


async def get_current_user(request: Request, session: AsyncSession = Depends(get_db_session)) -> User:
    user_id = read_session(request.cookies.get("riskdesk_session"))
    if user_id is None:
        raise HTTPException(401, "Sign in to continue.")
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Session is no longer valid.")
    return user


async def account_for_user(session: AsyncSession, user_id: int, *, lock: bool = False) -> Account:
    statement = select(Account).where(Account.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    account = (await session.execute(statement)).scalar_one_or_none()
    if account is None:
        raise HTTPException(500, "Trading account is missing for this user.")
    return account


async def account_payload(session: AsyncSession, account: Account) -> AccountOut:
    positions = list((await session.execute(select(Position).where(Position.account_id == account.id))).scalars())
    output: list[PositionOut] = []
    equity = float(account.cash_balance)
    for position in positions:
        price = await market_data.price(position.symbol)
        market_value = float(position.quantity) * price
        unrealized = (price - float(position.average_entry_price)) * float(position.quantity)
        equity += market_value
        output.append(PositionOut.model_validate(position).model_copy(update={
            "market_price": price,
            "market_value": market_value,
            "unrealized_pnl": unrealized,
        }))
    return AccountOut(cash_balance=account.cash_balance, equity=equity, positions=output)


async def persist_trade_risk(session: AsyncSession, order: Order, account: Account) -> None:
    """Persist a current risk snapshot and local CRO response for a filled order."""
    if order.status != OrderStatus.FILLED or order.executed_price is None or order.trade is None:
        return
    account_view = await account_payload(session, account)
    prices = market_data.history_prices(order.symbol)
    if len(prices) < 2:
        prices = [float(order.executed_price), float(order.executed_price) * 1.001, float(order.executed_price) * 0.999]
    position_value = float(order.filled_quantity) * float(order.executed_price)
    snapshot = risk_snapshot(prices, position_value, account_view.equity)
    provider = get_ai_provider()
    try:
        debrief = await provider.debrief(symbol=order.symbol, side=order.side.value, snapshot=snapshot, notional=position_value)
    except Exception:
        provider = AIProvider()
        debrief = await provider.debrief(symbol=order.symbol, side=order.side.value, snapshot=snapshot, notional=position_value)
    order.trade.risk_snapshot = snapshot
    order.trade.ai_debrief = debrief_payload(order.id, debrief, provider.name)
    await session.commit()


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "market_data": "streaming"}

@app.get("/api/ready")
async def readiness(session: AsyncSession = Depends(get_db_session)) -> dict[str, str]:
    await session.execute(select(1))
    return {"status": "ready", "database": "connected", "market_data": "streaming"}


@app.post("/api/auth/register", response_model=UserOut)
async def register(credentials: Credentials, response: Response, session: AsyncSession = Depends(get_db_session)) -> User:
    username = credentials.username.strip()
    if (await session.execute(select(User).where(User.username == username))).scalar_one_or_none():
        raise HTTPException(409, "Username is already taken. Please choose another username.")
    user = User(username=username, password_hash=hash_password(credentials.password))
    session.add(user)
    try:
        await session.flush()
        session.add(Account(user_id=user.id, cash_balance=Decimal(str(settings.initial_cash_balance))) )
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        if "username" in str(error.orig).lower():
            raise HTTPException(409, "Username is already taken. Please choose another username.") from error
        raise HTTPException(400, "Could not create the account.") from error
    response.set_cookie("riskdesk_session", create_session(user.id), httponly=True, samesite="lax", max_age=1209600)
    return user


@app.post("/api/auth/login", response_model=UserOut)
async def login(credentials: Credentials, request: Request, response: Response, session: AsyncSession = Depends(get_db_session)) -> User:
    username = credentials.username.strip()
    client_key = f"{request.client.host if request.client else 'unknown'}:{username.lower()}"
    if not login_allowed(client_key):
        raise HTTPException(429, "Too many login attempts. Please wait a few minutes and try again.")
    user = (await session.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is None or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(401, "Incorrect username or password.")
    response.set_cookie("riskdesk_session", create_session(user.id), httponly=True, samesite="lax", max_age=1209600)
    return user


@app.post("/api/auth/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie("riskdesk_session")
    return {"ok": True}


@app.get("/api/auth/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user


@app.get("/api/instruments", response_model=list[InstrumentOut])
async def instruments(_: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[Instrument]:
    return list((await session.execute(select(Instrument).where(Instrument.is_active.is_(True)).order_by(Instrument.symbol))).scalars())


@app.get("/api/market/prices")
async def prices(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> dict[str, Any]:
    items = list((await session.execute(select(Instrument).where(Instrument.is_active.is_(True)))).scalars())
    return await market_data.snapshot([item.symbol for item in items])


@app.get("/api/market/history/{symbol}")
async def market_history(symbol: str, _: User = Depends(get_current_user)) -> dict[str, list[dict[str, float | int]]]:
    return {"history": [{"timestamp": timestamp, "price": price} for timestamp, price in market_data.history[symbol.upper()]]}


@app.get("/api/account", response_model=AccountOut)
async def account(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> AccountOut:
    return await account_payload(session, await account_for_user(session, user.id))


@app.get("/api/market/candles/{symbol}", response_model=list[CandleOut])
async def market_candles(symbol: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[MarketCandle]:
    return list((await session.execute(select(MarketCandle).where(MarketCandle.symbol == symbol.upper()).order_by(MarketCandle.interval_start.desc()).limit(500))).scalars())[::-1]


@app.get("/api/account/equity", response_model=list[EquityPointOut])
async def account_equity(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[EquitySnapshot]:
    account = await account_for_user(session, user.id)
    return list((await session.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == account.id).order_by(EquitySnapshot.recorded_at.desc()).limit(500))).scalars())[::-1]


@app.get("/api/debriefs", response_model=list[DebriefOut])
async def debrief_history(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[dict[str, Any]]:
    account = await account_for_user(session, user.id)
    trades = list((await session.execute(select(Order).where(Order.account_id == account.id).options(selectinload(Order.trade)).order_by(Order.id.desc()).limit(100))).scalars())
    return [{"trade_id": order.id, **order.trade.ai_debrief} for order in trades if order.trade and order.trade.ai_debrief]


@app.get("/api/account/risk", response_model=RiskMetricsOut)
async def account_risk(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> RiskMetricsOut:
    account = await account_for_user(session, user.id)
    view = await account_payload(session, account)
    prices = market_data.history_prices("BTCUSD") or [1.0, 1.01, 0.99]
    position_value = sum(position.market_value or 0 for position in view.positions)
    return RiskMetricsOut(**risk_snapshot(prices, position_value, view.equity))


@app.post("/api/orders", response_model=OrderOut)
async def create_order(request: OrderRequest, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> Order:
    symbol = request.symbol.upper()
    instrument = (await session.execute(select(Instrument).where(Instrument.symbol == symbol, Instrument.is_active.is_(True)))).scalar_one_or_none()
    if instrument is None:
        raise HTTPException(404, "Instrument not found.")
    if request.asset_class != instrument.asset_class:
        raise HTTPException(400, f"{symbol} is classified as {instrument.asset_class.value}.")
    price = await market_data.price(symbol, instrument.data_symbol)
    account = await account_for_user(session, user.id)
    try:
        order = await execute_order(session, account.id, request.model_copy(update={"symbol": symbol}), price)
        if order.status == OrderStatus.FILLED:
            await session.refresh(order, ["trade"])
            await persist_trade_risk(session, order, account)
        await event_bus.publish("riskdesk.orders", {"order_id": order.id, "account_id": account.id, "status": order.status.value})
        return order
    except ExecutionError as error:
        await session.rollback()
        raise HTTPException(400, str(error)) from error


@app.get("/api/orders", response_model=list[OrderOut])
async def orders(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[Order]:
    account = await account_for_user(session, user.id)
    return list((await session.execute(select(Order).where(Order.account_id == account.id).order_by(Order.id.desc()).limit(100))).scalars())


@app.post("/api/positions/{symbol}/close", response_model=OrderOut)
async def close_position(symbol: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> Order:
    account = await account_for_user(session, user.id)
    position = (await session.execute(select(Position).where(Position.account_id == account.id, Position.symbol == symbol.upper()).with_for_update())).scalar_one_or_none()
    if position is None or position.quantity <= 0:
        raise HTTPException(404, "No open position exists for this symbol.")
    instrument = (await session.execute(select(Instrument).where(Instrument.symbol == symbol.upper()))).scalar_one()
    price = await market_data.price(symbol.upper(), instrument.data_symbol)
    request = OrderRequest(symbol=symbol.upper(), asset_class=instrument.asset_class, side=OrderSide.SELL, quantity=position.quantity)
    try:
        return await execute_order(session, account.id, request, price)
    except ExecutionError as error:
        await session.rollback()
        raise HTTPException(400, str(error)) from error


@app.delete("/api/orders/{order_id}", response_model=OrderOut)
async def cancel_order(order_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> Order:
    account = await account_for_user(session, user.id)
    order = (await session.execute(select(Order).where(Order.id == order_id, Order.account_id == account.id).with_for_update())).scalar_one_or_none()
    if order is None:
        raise HTTPException(404, "Order not found.")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(400, "Only pending orders can be cancelled.")
    order.status = OrderStatus.CANCELLED
    order.rejection_reason = "Cancelled by user"
    await session.commit()
    return order


@app.get("/api/trades", response_model=list[TradeOut])
async def trades(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> list[Any]:
    account = await account_for_user(session, user.id)
    statement = select(Order).where(Order.account_id == account.id).options(selectinload(Order.trade)).order_by(Order.id.desc()).limit(100)
    orders_with_trades = list((await session.execute(statement)).scalars())
    return [order.trade for order in orders_with_trades if order.trade is not None]


@app.get("/api/debriefs/{trade_id}", response_model=DebriefOut)
async def debrief(trade_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)) -> dict[str, Any]:
    account = await account_for_user(session, user.id)
    order = (await session.execute(select(Order).where(Order.id == trade_id, Order.account_id == account.id).options(selectinload(Order.trade)))).scalar_one_or_none()
    if order is None or order.trade is None or order.trade.ai_debrief is None:
        raise HTTPException(404, "No debrief is available for this trade yet.")
    return {"trade_id": order.id, **order.trade.ai_debrief}


@app.websocket("/ws/market")
async def market_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        async with market_data.subscribe() as queue:
            await websocket.send_json({"type": "snapshot", "data": await market_data.snapshot(["BTCUSD", "ETHUSD", "AAPL", "EURUSD", "GC"])})
            while True:
                await websocket.send_json({"type": "tick", "data": await queue.get()})
    except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
        return
