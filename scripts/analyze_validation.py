#!/usr/bin/env python3
"""Analyze validation data from trades.jsonl and model_monitor.jsonl.

Usage:
    python3 scripts/analyze_validation.py
    python3 scripts/analyze_validation.py --trades trades.jsonl
    python3 scripts/analyze_validation.py --monitor data/model_monitor.jsonl
    python3 scripts/analyze_validation.py --go-live-check
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

# Go-live thresholds (mirror docs/GO_LIVE_CRITERIA.md)
PAPER_MIN_TRADES = 30
PAPER_MIN_WIN_RATE = 0.55
PAPER_MIN_NET_PNL = 0.0
PAPER_MIN_AVG_NET = 0.10

MONITOR_MIN_SNAPSHOTS = 5000
MONITOR_MIN_EDGE_FREQ = 0.02
MONITOR_MIN_PERSISTENCE = 0.50
MONITOR_MAX_FALSE_EDGE = 0.05


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def analyze_trades(path: Path) -> dict:
    trades = load_jsonl(path)
    if not trades:
        return {"count": 0, "error": f"No trades found at {path}"}

    wins = [t for t in trades if t.get("net_profit", 0) > 0]
    losses = [t for t in trades if t.get("net_profit", 0) <= 0]
    net_pnl = sum(t.get("net_profit", 0) for t in trades)
    gross_pnl = sum(t.get("gross_profit", 0) for t in trades)

    exit_reasons: dict[str, int] = defaultdict(int)
    for t in trades:
        exit_reasons[t.get("exit_reason", "unknown")] += 1

    return {
        "count": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": len(wins) / len(trades) if trades else 0.0,
        "net_pnl": round(net_pnl, 2),
        "gross_pnl": round(gross_pnl, 2),
        "avg_net": round(net_pnl / len(trades), 4) if trades else 0.0,
        "avg_edge_pct": round(
            sum(t.get("edge_pct", 0) for t in trades) / len(trades), 2,
        ) if trades else 0.0,
        "max_loss": round(min((t.get("net_profit", 0) for t in trades), default=0), 2),
        "max_win": round(max((t.get("net_profit", 0) for t in trades), default=0), 2),
        "paper_trades": sum(1 for t in trades if t.get("paper_trade")),
        "exit_reasons": dict(exit_reasons),
    }


def analyze_monitor(path: Path) -> dict:
    records = load_jsonl(path)
    if not records:
        return {"count": 0, "error": f"No monitor data at {path}"}

    edges_6 = 0
    edges_15 = 0
    total = len(records)

    # Group by match for persistence analysis
    by_match: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        mid = r.get("match_id", r.get("market_id", "unknown"))
        by_match[mid].append(r)
        edge = abs(r.get("edge_pct", 0))
        if edge >= 6.0:
            edges_6 += 1
        if edge >= 15.0:
            edges_15 += 1

    # Edge persistence: edge >= 6% then still >= 2% within 60s
    persisted = 0
    edge_events = 0
    for snapshots in by_match.values():
        snapshots.sort(key=lambda x: x.get("timestamp", 0))
        for i, snap in enumerate(snapshots):
            if abs(snap.get("edge_pct", 0)) < 6.0:
                continue
            edge_events += 1
            t0 = snap.get("timestamp", 0)
            for j in range(i + 1, len(snapshots)):
                t1 = snapshots[j].get("timestamp", 0)
                if t1 - t0 > 60:
                    break
                if abs(snapshots[j].get("edge_pct", 0)) >= 2.0:
                    persisted += 1
                    break

    return {
        "count": total,
        "matches": len(by_match),
        "edge_6pct_count": edges_6,
        "edge_6pct_freq": round(edges_6 / total, 4) if total else 0.0,
        "edge_15pct_count": edges_15,
        "false_edge_rate": round(edges_15 / edges_6, 4) if edges_6 else 0.0,
        "edge_events": edge_events,
        "edge_persistence_60s": round(persisted / edge_events, 4) if edge_events else 0.0,
        "avg_edge_pct": round(
            sum(abs(r.get("edge_pct", 0)) for r in records) / total, 2,
        ) if total else 0.0,
    }


def check_go_live(trades: dict, monitor: dict) -> dict:
    checks = {}

    if trades.get("count", 0) > 0:
        checks["paper_min_trades"] = trades["count"] >= PAPER_MIN_TRADES
        checks["paper_win_rate"] = trades["win_rate"] >= PAPER_MIN_WIN_RATE
        checks["paper_net_pnl"] = trades["net_pnl"] > PAPER_MIN_NET_PNL
        checks["paper_avg_net"] = trades["avg_net"] >= PAPER_MIN_AVG_NET
    else:
        checks["paper_data"] = False

    if monitor.get("count", 0) > 0:
        checks["monitor_snapshots"] = monitor["count"] >= MONITOR_MIN_SNAPSHOTS
        checks["monitor_edge_freq"] = monitor["edge_6pct_freq"] >= MONITOR_MIN_EDGE_FREQ
        checks["monitor_persistence"] = (
            monitor["edge_persistence_60s"] >= MONITOR_MIN_PERSISTENCE
        )
        checks["monitor_false_edge"] = (
            monitor["false_edge_rate"] <= MONITOR_MAX_FALSE_EDGE
        )
    else:
        checks["monitor_data"] = False

    passed = all(v for v in checks.values())
    return {"passed": passed, "checks": checks}


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze validation data")
    parser.add_argument("--trades", default="trades.jsonl", help="Trades log path")
    parser.add_argument(
        "--monitor", default="data/model_monitor.jsonl", help="Monitor log path",
    )
    parser.add_argument(
        "--go-live-check", action="store_true", help="Evaluate go-live criteria",
    )
    args = parser.parse_args()

    trades = analyze_trades(Path(args.trades))
    monitor = analyze_monitor(Path(args.monitor))

    print("=== Trade Analysis ===")
    print(json.dumps(trades, indent=2))

    print("\n=== Model Monitor Analysis ===")
    print(json.dumps(monitor, indent=2))

    if args.go_live_check:
        result = check_go_live(trades, monitor)
        print("\n=== Go-Live Check ===")
        print(json.dumps(result, indent=2))
        if not result["passed"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
