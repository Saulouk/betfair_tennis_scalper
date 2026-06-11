"""Shared backtest simulation engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .ticks import ticks_between


@dataclass
class BacktestParams:
    min_edge: float = 0.06
    min_odds: float = 1.15
    max_odds: float = 4.00
    stop_loss_ticks: int = 4
    target_profit_ticks: int = 3
    max_hold_seconds: int = 60
    edge_gone_threshold: float = 0.02
    commission_rate: float = 0.05
    stake: float = 10.0
    min_net_profit: float = 0.0


def find_real_odds(
    bf_tape: list[dict],
    target_ts: float,
    selection_id: int,
) -> dict[str, float] | None:
    """Binary search for closest Betfair tick to target_ts."""
    if not bf_tape:
        return None

    lo, hi = 0, len(bf_tape) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if bf_tape[mid]["ts"] < target_ts:
            lo = mid + 1
        else:
            hi = mid

    best_idx = lo
    best_diff = abs(bf_tape[lo]["ts"] - target_ts)
    if lo > 0:
        diff = abs(bf_tape[lo - 1]["ts"] - target_ts)
        if diff < best_diff:
            best_idx = lo - 1
            best_diff = diff

    if best_diff > 5.0:
        return None

    runners = bf_tape[best_idx].get("runners", {})
    return runners.get(selection_id) or runners.get(str(selection_id))


def simulate_trades(
    model_tape: list[dict],
    bf_tape: list[dict],
    params: BacktestParams | None = None,
) -> list[dict]:
    """Simulate trades using model decisions + real Betfair odds."""
    p = params or BacktestParams()
    trades: list[dict] = []
    position: dict | None = None

    for model_entry in model_tape:
        ts = model_entry["unix_ts"]
        sel_id = model_entry["selection_id"]
        model_odds = model_entry["model_odds_p1"]
        if model_odds <= 0:
            continue

        real = find_real_odds(bf_tape, ts, sel_id)
        if real is None:
            continue

        real_back = real.get("back", 0)
        real_lay = real.get("lay", 0)
        if real_back <= 0 or real_lay <= 0:
            continue

        if position is not None:
            hold_time = ts - position["entry_ts"]
            exit_price = real_lay if position["side"] == "BACK" else real_back
            exit_reason = None

            if position["side"] == "BACK":
                ticks_against = max(0, ticks_between(position["entry_price"], exit_price))
                ticks_for = max(0, ticks_between(exit_price, position["entry_price"]))
            else:
                ticks_against = max(0, ticks_between(exit_price, position["entry_price"]))
                ticks_for = max(0, ticks_between(position["entry_price"], exit_price))

            if ticks_against >= p.stop_loss_ticks:
                exit_reason = "stop_loss"
            if not exit_reason and ticks_for >= p.target_profit_ticks:
                exit_reason = "target_reached"
            if not exit_reason and hold_time >= p.max_hold_seconds:
                exit_reason = "time_exit"
            if not exit_reason:
                current_edge = abs(real_back - model_odds) / model_odds
                if current_edge < p.edge_gone_threshold:
                    exit_reason = "edge_gone"

            if exit_reason:
                if position["side"] == "BACK":
                    gross = p.stake * (position["entry_price"] - exit_price) / position["entry_price"]
                else:
                    gross = p.stake * (exit_price - position["entry_price"]) / position["entry_price"]
                commission = max(0, gross) * p.commission_rate
                net = gross - commission
                trades.append({
                    "entry_ts": position["entry_ts"],
                    "exit_ts": ts,
                    "side": position["side"],
                    "entry_price": position["entry_price"],
                    "exit_price": round(exit_price, 2),
                    "model_odds": position["model_odds"],
                    "edge_pct": position["edge_pct"],
                    "hold_seconds": round(hold_time, 1),
                    "exit_reason": exit_reason,
                    "gross_pnl": round(gross, 4),
                    "commission": round(commission, 4),
                    "net_pnl": round(net, 4),
                    "stake": p.stake,
                })
                position = None
            continue

        if real_back < p.min_odds or real_back > p.max_odds:
            continue

        edge = abs(real_back - model_odds) / model_odds
        if edge < p.min_edge:
            continue

        if real_back > model_odds:
            side, entry_price = "BACK", real_back
        else:
            side, entry_price = "LAY", real_lay

        gross = p.stake * abs(entry_price - model_odds) / model_odds
        net = gross - gross * p.commission_rate
        if net < p.min_net_profit:
            continue

        position = {
            "entry_ts": ts,
            "entry_price": entry_price,
            "side": side,
            "model_odds": model_odds,
            "edge_pct": round(edge * 100, 2),
        }

    if position is not None and model_tape:
        trades.append({
            "entry_ts": position["entry_ts"],
            "exit_ts": model_tape[-1]["unix_ts"],
            "side": position["side"],
            "entry_price": position["entry_price"],
            "exit_price": position["entry_price"],
            "model_odds": position["model_odds"],
            "edge_pct": position["edge_pct"],
            "hold_seconds": 0,
            "exit_reason": "data_end",
            "gross_pnl": 0, "commission": 0, "net_pnl": 0,
            "stake": p.stake,
        })

    return trades


def summarize_trades(trades: list[dict]) -> dict[str, Any]:
    if not trades:
        return {"count": 0, "net_pnl": 0, "win_rate": 0}
    wins = sum(1 for t in trades if t.get("net_pnl", 0) > 0)
    net = sum(t.get("net_pnl", 0) for t in trades)
    return {
        "count": len(trades),
        "wins": wins,
        "win_rate": round(wins / len(trades), 4),
        "net_pnl": round(net, 2),
    }
