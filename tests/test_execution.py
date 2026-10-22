from decimal import Decimal

from app.db.models import OrderSide
from app.services.execution import limit_is_marketable, simulated_fill_price


def test_buy_fill_includes_positive_execution_costs() -> None:
    fill, slippage_bps = simulated_fill_price(OrderSide.BUY, 100.0)
    assert fill > Decimal("100")
    assert slippage_bps == Decimal("3.0000")


def test_sell_fill_includes_negative_price_impact() -> None:
    fill, _ = simulated_fill_price(OrderSide.SELL, 100.0)
    assert fill < Decimal("100")


def test_limit_marketability_respects_direction() -> None:
    assert limit_is_marketable(OrderSide.BUY, Decimal("100"), Decimal("101"))
    assert not limit_is_marketable(OrderSide.BUY, Decimal("100"), Decimal("99"))
    assert limit_is_marketable(OrderSide.SELL, Decimal("100"), Decimal("99"))
    assert not limit_is_marketable(OrderSide.SELL, Decimal("100"), Decimal("101"))
