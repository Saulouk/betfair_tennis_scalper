#!/usr/bin/env python3
"""Post-match backtester — merges live model tape with real Betfair historical data.

During a live match, the bot saves model_tape.jsonl: what the model calculated
at each second (model odds, score state, timestamps).

After the match, download the Betfair historical data file for that market.
This script merges the two: for each model snapshot, it finds the REAL
(non-delayed) Betfair odds at that timestamp and checks for edges.

Then it simulates the full trading logic: entry when edge > 6%, exit on
3-tick target / 4-tick stop loss / 60s timeout / edge gone.

Usage:
    python3 backtest_match.py data/historical/1.234567.bz2
    python3 backtest_match.py data/historical/1.234567.bz2 --market 1.234567
    python3 backtest_match.py data/historical/ --all

How to get Betfair historical data:
    1. Go to https://historicdata.betfair.com
    2. Login with your Betfair account
    3. Select Tennis > date > download the .bz2 or .tar.bz2 file
    4. Place in data/historical/
"""

from __future__ import annotations

import argparse
import bz2
import json
import sys
import tarfile
from collections import defaultdict
from pathlib import Path

from bot.backtest_engine import BacktestParams, simulate_trades

MODEL_TAPE_FILE = Path("data/model_tape.jsonl")

DEFAULT_PARAMS = BacktestParams(
    min_edge=0.06,
    min_odds=1.15,
    max_odds=4.00,
    stop_loss_ticks=4,
    target_profit_ticks=3,
    max_hold_seconds=60,
    edge_gone_threshold=0.02,
    commission_rate=0.05,
    stake=10.0,
    min_net_profit=0.0,
)


# -----------------------------------------------------------------------
# Parse Betfair historical data
# -----------------------------------------------------------------------

def parse_betfair_historical(path: Path) -> dict[str, list[dict]]:
    """Parse a Betfair historical .bz2 or .tar.bz2 file.

    Returns dict of market_id -> list of tick snapshots sorted by time.
    Each tick: {"ts": epoch_seconds, "runners": {sel_id: {"back": x, "lay": y}}}
    """
    markets: dict[str, list[dict]] = defaultdict(list)
    state: dict[str, dict[int, dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: {"back": 0, "lay": 0})
    )

    lines = _read_lines(path)
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        if msg.get("op", "") != "mcm":
            continue

        pt = msg.get("pt", 0)
        ts = pt / 1000.0 if pt else 0

        for mc in msg.get("mc", []):
            market_id = mc.get("id", "")
            if not market_id:
                continue

            in_play = False
            md = mc.get("marketDefinition")
            if md:
                in_play = md.get("inPlay", False)

            for rc in mc.get("rc", []):
                sel_id = rc.get("id", 0)
                if sel_id == 0:
                    continue

                runner_state = state[market_id][sel_id]

                atb = rc.get("atb", [])
                if atb:
                    best = max(atb, key=lambda x: x[0])
                    runner_state["back"] = best[0]

                atl = rc.get("atl", [])
                if atl:
                    best = min(atl, key=lambda x: x[0])
                    runner_state["lay"] = best[0]

                ltp = rc.get("ltp")
                if ltp and runner_state["back"] == 0:
                    runner_state["back"] = ltp
                if ltp and runner_state["lay"] == 0:
                    runner_state["lay"] = ltp

            if ts > 0 and in_play:
                snapshot = {
                    "ts": ts,
                    "runners": {
                        sel_id: {"back": s["back"], "lay": s["lay"]}
                        for sel_id, s in state[market_id].items()
                        if s["back"] > 0 or s["lay"] > 0
                    },
                }
                if snapshot["runners"]:
                    markets[market_id].append(snapshot)

    for mid in markets:
        markets[mid].sort(key=lambda x: x["ts"])

    return dict(markets)


def _read_lines(path: Path) -> list[str]:
    """Read lines from .bz2, .tar.bz2, or plain JSON file."""
    name = path.name.lower()

    if name.endswith(".tar.bz2") or name.endswith(".tar"):
        lines = []
        with tarfile.open(str(path), "r:*") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    f = tar.extractfile(member)
                    if f:
                        content = f.read()
                        try:
                            content = bz2.decompress(content)
                        except Exception:
                            pass
                        lines.extend(content.decode("utf-8", errors="replace").splitlines())
        return lines

    if name.endswith(".bz2"):
        with bz2.open(str(path), "rt", encoding="utf-8") as f:
            return f.readlines()

    with open(path, "r") as f:
        return f.readlines()


# -----------------------------------------------------------------------
# Load model tape
# -----------------------------------------------------------------------

def load_model_tape(market_id: str | None = None) -> dict[str, list[dict]]:
    """Load model_tape.jsonl, indexed by market_id."""
    if not MODEL_TAPE_FILE.exists():
        print(f"ERROR: {MODEL_TAPE_FILE} not found. Run the bot in paper mode first.")
        sys.exit(1)

    tape: dict[str, list[dict]] = defaultdict(list)
    with open(MODEL_TAPE_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            mid = entry.get("market_id", "")
            if market_id and mid != market_id:
                continue
            tape[mid].append(entry)

    for mid in tape:
        tape[mid].sort(key=lambda x: x["unix_ts"])

    return dict(tape)


def _enrich_trades(trades: list[dict], model_tape: list[dict]) -> list[dict]:
    """Add player/tournament metadata from model tape entries."""
    by_ts = {e["unix_ts"]: e for e in model_tape}
    enriched = []
    for t in trades:
        entry = by_ts.get(t["entry_ts"], {})
        enriched.append({
            **t,
            "score_at_entry": (
                f"P{entry.get('point_score', [])} "
                f"G{entry.get('game_score', [])} "
                f"S{entry.get('set_score', [])}"
            ),
            "player1": entry.get("player1", ""),
            "player2": entry.get("player2", ""),
            "tournament": entry.get("tournament", ""),
        })
    return enriched


# -----------------------------------------------------------------------
# Report
# -----------------------------------------------------------------------

def print_report(trades: list[dict], market_id: str) -> None:
    if not trades:
        print(f"\nNo trades generated for market {market_id}")
        return

    print(f"\n{'=' * 80}")
    print(f"BACKTEST RESULTS — Market {market_id}")
    print(f"{'=' * 80}")

    player_info = trades[0].get("player1", "")
    if player_info:
        print(f"  {trades[0].get('player1', '')} v {trades[0].get('player2', '')}")
        print(f"  {trades[0].get('tournament', '')}")

    print(f"\n{'#':>3}  {'Side':>4}  {'Entry':>6}  {'Exit':>6}  {'Model':>6}  "
          f"{'Edge%':>6}  {'Hold':>5}  {'Reason':>15}  {'Net P&L':>8}")
    print("-" * 80)

    total_pnl = 0
    wins = 0

    for i, t in enumerate(trades, 1):
        net = t["net_pnl"]
        total_pnl += net
        if net > 0:
            wins += 1

        print(f"{i:>3}  {t['side']:>4}  {t['entry_price']:>6.2f}  {t['exit_price']:>6.2f}  "
              f"{t['model_odds']:>6.2f}  {t['edge_pct']:>5.1f}%  "
              f"{t['hold_seconds']:>4.0f}s  {t['exit_reason']:>15}  "
              f"{'£' + f'{net:+.2f}':>8}")

    n = len(trades)
    wr = wins / n * 100 if n else 0
    avg_hold = sum(t["hold_seconds"] for t in trades) / n if n else 0
    total_commission = sum(t["commission"] for t in trades)

    print("-" * 80)
    print(f"\n  Total trades:    {n}")
    print(f"  Win rate:        {wr:.1f}%")
    print(f"  Gross P&L:       £{sum(t['gross_pnl'] for t in trades):+.2f}")
    print(f"  Commission:      £{total_commission:.2f}")
    print(f"  Net P&L:         £{total_pnl:+.2f}")
    print(f"  Avg hold time:   {avg_hold:.1f}s")

    reasons: dict[str, int] = {}
    for t in trades:
        r = t["exit_reason"]
        reasons[r] = reasons.get(r, 0) + 1
    print(f"\n  Exit reasons:")
    for r, count in sorted(reasons.items(), key=lambda x: -x[1]):
        print(f"    {r:>15}: {count}")

    print(f"\n  By edge size:")
    for lo, hi in [(6, 8), (8, 10), (10, 15), (15, 100)]:
        bucket = [t for t in trades if lo <= t["edge_pct"] < hi]
        if bucket:
            bwr = sum(1 for t in bucket if t["net_pnl"] > 0) / len(bucket) * 100
            bavg = sum(t["net_pnl"] for t in bucket) / len(bucket)
            label = f"{lo}-{hi}%" if hi < 100 else f"{lo}%+"
            print(f"    {label:>8}: {len(bucket)} trades, {bwr:.0f}% win, avg £{bavg:+.3f}")

    print(f"\n{'=' * 80}")
    if n >= 5 and wr > 55 and total_pnl > 0:
        print("VERDICT: Edge confirmed with real odds. Strategy looks viable.")
    elif n >= 5 and wr > 50:
        print("VERDICT: Marginal results. More matches needed.")
    elif n < 5:
        print("VERDICT: Too few trades to judge. Collect more data.")
    else:
        print("VERDICT: No edge with real odds. Review parameters.")
    print("=" * 80)


# -----------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backtest model tape against real Betfair historical data"
    )
    parser.add_argument("historical_path", type=str,
                        help="Path to Betfair .bz2 file or directory of .bz2 files")
    parser.add_argument("--market", type=str, help="Specific market ID to backtest")
    parser.add_argument("--all", action="store_true",
                        help="Process all .bz2 files in directory")
    args = parser.parse_args()

    hist_path = Path(args.historical_path)

    if hist_path.is_dir():
        files = sorted(hist_path.glob("*.bz2"))
        if not files:
            files = sorted(hist_path.glob("**/*.bz2"))
        if not files:
            print(f"No .bz2 files found in {hist_path}")
            sys.exit(1)
    else:
        files = [hist_path]

    model_tape = load_model_tape(args.market)
    print(f"Model tape: {sum(len(v) for v in model_tape.values())} entries "
          f"across {len(model_tape)} markets")

    all_trades: list[dict] = []

    for f in files:
        print(f"\nParsing {f.name}...")
        bf_markets = parse_betfair_historical(f)
        print(f"  Found {len(bf_markets)} markets, "
              f"{sum(len(v) for v in bf_markets.values())} ticks")

        for market_id, bf_tape in bf_markets.items():
            if args.market and market_id != args.market:
                continue

            if market_id not in model_tape:
                continue

            print(f"\n  Backtesting market {market_id}...")
            print(f"    Model ticks: {len(model_tape[market_id])}")
            print(f"    Betfair ticks: {len(bf_tape)}")

            raw_trades = simulate_trades(
                model_tape[market_id], bf_tape, DEFAULT_PARAMS,
            )
            trades = _enrich_trades(raw_trades, model_tape[market_id])
            all_trades.extend(trades)
            print_report(trades, market_id)

    if len(all_trades) > 0 and len(set(t.get("tournament", "") for t in all_trades)) > 0:
        print(f"\n\n{'=' * 80}")
        print(f"OVERALL SUMMARY — {len(all_trades)} trades across all markets")
        print(f"{'=' * 80}")
        total_pnl = sum(t["net_pnl"] for t in all_trades)
        wins = sum(1 for t in all_trades if t["net_pnl"] > 0)
        n = len(all_trades)
        wr = wins / n * 100 if n else 0
        print(f"  Win rate:  {wr:.1f}%")
        print(f"  Net P&L:   £{total_pnl:+.2f}")
        print(f"  Per trade: £{total_pnl / n:+.3f}" if n else "")
        print("=" * 80)


if __name__ == "__main__":
    main()
