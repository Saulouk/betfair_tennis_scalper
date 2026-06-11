"""Unit tests for shared backtest engine."""

from bot.backtest_engine import BacktestParams, find_real_odds, simulate_trades, summarize_trades


def test_find_real_odds_closest_tick():
    tape = [
        {"ts": 100.0, "runners": {1: {"back": 2.0, "lay": 2.02}}},
        {"ts": 105.0, "runners": {1: {"back": 2.04, "lay": 2.06}}},
    ]
    result = find_real_odds(tape, 103.0, 1)
    assert result is not None
    assert result["back"] == 2.04  # closer to ts=105 than ts=100


def test_simulate_trades_entry_and_exit():
    model_tape = [
        {
            "unix_ts": 100.0,
            "selection_id": 1,
            "model_odds_p1": 1.90,
        },
        {
            "unix_ts": 110.0,
            "selection_id": 1,
            "model_odds_p1": 1.90,
        },
    ]
    bf_tape = [
        {"ts": 100.0, "runners": {1: {"back": 2.10, "lay": 2.12}}},
        {"ts": 110.0, "runners": {1: {"back": 1.95, "lay": 1.97}}},
    ]
    params = BacktestParams(min_edge=0.05, max_hold_seconds=30)
    trades = simulate_trades(model_tape, bf_tape, params)
    assert len(trades) >= 1
    assert trades[0]["side"] == "BACK"
    summary = summarize_trades(trades)
    assert summary["count"] == len(trades)
