#!/usr/bin/env python3
"""Grid-search min_edge and max_hold_seconds on backtest data.

Usage:
    python3 scripts/parameter_sweep.py data/historical/1.234.bz2
    python3 scripts/parameter_sweep.py data/historical/ --all
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backtest_match import load_model_tape, parse_betfair_historical  # noqa: E402
from bot.backtest_engine import BacktestParams, simulate_trades, summarize_trades  # noqa: E402

MIN_EDGES = [0.04, 0.05, 0.06, 0.07, 0.08]
MAX_HOLDS = [30, 45, 60, 90]


def run_sweep(historical_path: Path, market_id: str | None = None) -> list[dict]:
    bf_data = parse_betfair_historical(historical_path)
    tape = load_model_tape(market_id)
    results = []

    for mid, model_entries in tape.items():
        if market_id and mid != market_id:
            continue
        bf_tape = bf_data.get(mid, [])
        if not bf_tape:
            continue

        for min_edge in MIN_EDGES:
            for max_hold in MAX_HOLDS:
                params = BacktestParams(min_edge=min_edge, max_hold_seconds=max_hold)
                trades = simulate_trades(model_entries, bf_tape, params)
                summary = summarize_trades(trades)
                results.append({
                    "market_id": mid,
                    "min_edge": min_edge,
                    "max_hold_seconds": max_hold,
                    **summary,
                })

    return sorted(results, key=lambda r: -r["net_pnl"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Parameter sweep backtester")
    parser.add_argument("path", help="Historical .bz2 file or directory")
    parser.add_argument("--market", help="Specific market ID")
    parser.add_argument("--output", default="data/parameter_sweep.json")
    parser.add_argument("--all", action="store_true", help="Sweep all files in directory")
    args = parser.parse_args()

    path = Path(args.path)
    all_results: list[dict] = []

    if path.is_dir() and args.all:
        files = sorted(path.glob("*.bz2")) + sorted(path.glob("*.tar.bz2"))
        for f in files:
            all_results.extend(run_sweep(f, args.market))
    else:
        all_results = run_sweep(path, args.market)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(all_results, indent=2))

    print(f"Sweep complete: {len(all_results)} combinations")
    if all_results:
        best = all_results[0]
        print(f"Best: edge={best['min_edge']}, hold={best['max_hold_seconds']}s, "
              f"net=£{best['net_pnl']:.2f}, trades={best['count']}, "
              f"win_rate={best['win_rate']*100:.1f}%")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
