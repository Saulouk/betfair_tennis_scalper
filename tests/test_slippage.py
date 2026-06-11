"""Unit tests for slippage tracking in trade logs."""

import pytest

from bot.logger import TradeLogger
from bot.models import ExitReason, Position, Side, TradeLog
from bot.trade_store import TradeStore


@pytest.fixture
def store(tmp_path):
    return TradeStore(tmp_path / "test.db")


def test_trade_log_includes_slippage(store):
    pos = Position(
        market_id="1.234",
        selection_id=99,
        side=Side.BACK,
        entry_odds=2.02,
        signal_price=2.00,
        fill_price=2.02,
        stake=10.0,
        event_name="A v B",
    )
    logger = TradeLogger(paper_mode=True)
    logger._store = store

    import asyncio
    asyncio.get_event_loop().run_until_complete(
        logger.log_trade(pos, 1.98, 0.15, ExitReason.TARGET_REACHED)
    )

    trades = store.get_recent_trades(1)
    assert trades[0]["signal_price"] == 2.0
    assert trades[0]["fill_price"] == 2.02
    assert trades[0]["slippage_ticks"] == 1


def test_slippage_stats(store):
    for slip in [0, 1, 2]:
        store.insert_trade(TradeLog(
            timestamp="2026-06-11T12:00:00+00:00",
            trade_id=f"t{slip}",
            signal_price=2.0,
            fill_price=2.0 + slip * 0.02,
            slippage_ticks=slip,
            net_profit=0.1,
            paper_trade=True,
        ))
    stats = store.get_slippage_stats()
    assert stats["total_trades"] == 3
    assert stats["max_slippage_ticks"] == 2
