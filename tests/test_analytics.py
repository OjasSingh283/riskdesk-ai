from app.services.analytics import max_drawdown, risk_snapshot, rsi, sharpe


def test_rsi_detects_uptrend() -> None:
    assert rsi([float(value) for value in range(1, 17)]) == 100.0


def test_max_drawdown_is_peak_to_trough() -> None:
    assert max_drawdown([100.0, 120.0, 90.0, 110.0]) == 25.0


def test_sharpe_returns_none_without_enough_observations() -> None:
    assert sharpe([100.0, 101.0]) is None


def test_risk_snapshot_contains_concentration() -> None:
    snapshot = risk_snapshot([100.0, 101.0, 99.0], position_value=25.0, equity=100.0)
    assert snapshot["position_concentration_pct"] == 25.0
    assert "maximum_drawdown_pct" in snapshot
