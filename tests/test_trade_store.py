"""Unit tests for SQLite trade storage."""

import pytest

from bot.models import TradeLog
from bot.trade_store import TradeStore


@pytest.fixture
def store(tmp_path):
    return TradeStore(tmp_path / "test.db")


def test_insert_and_retrieve(store):
    entry = TradeLog(
        timestamp="2026-06-11T12:00:00+00:00",
        trade_id="t1",
        market_id="1.234",
        event_name="Player A v Player B",
        side="BACK",
        entry_odds=1.85,
        exit_odds=1.82,
        stake=10.0,
        gross_profit=0.16,
        commission=0.01,
        net_profit=0.15,
        hold_seconds=12.0,
        exit_reason="target_reached",
        edge_pct=7.2,
        paper_trade=True,
    )
    store.insert_trade(entry)
    trades = store.get_recent_trades(10)
    assert len(trades) == 1
    assert trades[0]["net_profit"] == 0.15


def test_daily_pnl_series(store):
    for i, net in enumerate([0.5, -0.2, 0.3]):
        store.insert_trade(TradeLog(
            timestamp=f"2026-06-{10+i}T12:00:00+00:00",
            trade_id=f"t{i}",
            net_profit=net,
            paper_trade=True,
        ))
    series = store.get_daily_pnl_series(30)
    assert len(series) == 3


def test_equity_curve(store):
    for i, net in enumerate([0.5, -0.2, 0.3]):
        store.insert_trade(TradeLog(
            timestamp=f"2026-06-11T1{i}:00:00+00:00",
            trade_id=f"e{i}",
            net_profit=net,
            paper_trade=True,
        ))
    curve = store.get_equity_curve(30)
    assert len(curve) == 3
    assert curve[-1]["cumulative_pnl"] == pytest.approx(0.6, abs=0.01)
