"""Go-live validation logic shared by CLI and dashboard."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

PAPER_MIN_TRADES = 30
PAPER_MIN_WIN_RATE = 0.55
PAPER_MIN_NET_PNL = 0.0
PAPER_MIN_AVG_NET = 0.10

MONITOR_MIN_SNAPSHOTS = 5000
MONITOR_MIN_EDGE_FREQ = 0.02
MONITOR_MIN_PERSISTENCE = 0.50
MONITOR_MAX_FALSE_EDGE = 0.05


def load_jsonl(path: Path, limit: int | None = None) -> list[dict]:
    if not path.exists():
        return []
    records: list[dict] = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    if limit is not None and len(records) > limit:
        return records[-limit:]
    return records


def tail_jsonl(path: Path, limit: int = 100) -> list[dict]:
    return load_jsonl(path, limit=limit)


def analyze_trades(path: Path) -> dict:
    trades = load_jsonl(path)
    if not trades:
        return {"count": 0, "error": f"No trades found at {path}"}

    wins = [t for t in trades if t.get("net_profit", 0) > 0]
    net_pnl = sum(t.get("net_profit", 0) for t in trades)

    exit_reasons: dict[str, int] = defaultdict(int)
    for t in trades:
        exit_reasons[t.get("exit_reason", "unknown")] += 1

    return {
        "count": len(trades),
        "wins": len(wins),
        "losses": len(trades) - len(wins),
        "win_rate": len(wins) / len(trades) if trades else 0.0,
        "net_pnl": round(net_pnl, 2),
        "gross_pnl": round(sum(t.get("gross_profit", 0) for t in trades), 2),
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
    by_match: dict[str, list[dict]] = defaultdict(list)

    for r in records:
        mid = r.get("match_id", r.get("market_id", "unknown"))
        by_match[mid].append(r)
        edge = abs(r.get("p1_edge_pct", r.get("edge_pct", 0)))
        if edge >= 6.0:
            edges_6 += 1
        if edge >= 15.0:
            edges_15 += 1

    persisted = 0
    edge_events = 0
    for snapshots in by_match.values():
        snapshots.sort(key=lambda x: x.get("ts", x.get("timestamp", "")))
        for i, snap in enumerate(snapshots):
            edge = abs(snap.get("p1_edge_pct", snap.get("edge_pct", 0)))
            if edge < 6.0:
                continue
            edge_events += 1
            t0 = _parse_ts(snap)
            for j in range(i + 1, len(snapshots)):
                t1 = _parse_ts(snapshots[j])
                if t1 - t0 > 60:
                    break
                if abs(snapshots[j].get("p1_edge_pct", snapshots[j].get("edge_pct", 0))) >= 2.0:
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
            sum(abs(r.get("p1_edge_pct", r.get("edge_pct", 0))) for r in records) / total, 2,
        ) if total else 0.0,
    }


def _parse_ts(record: dict) -> float:
    from datetime import datetime
    ts = record.get("timestamp", record.get("ts", 0))
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0
    return 0.0


def check_go_live(trades: dict, monitor: dict) -> dict:
    checks: dict[str, bool] = {}
    criteria: list[dict] = []

    if trades.get("count", 0) > 0:
        checks["paper_min_trades"] = trades["count"] >= PAPER_MIN_TRADES
        checks["paper_win_rate"] = trades["win_rate"] >= PAPER_MIN_WIN_RATE
        checks["paper_net_pnl"] = trades["net_pnl"] > PAPER_MIN_NET_PNL
        checks["paper_avg_net"] = trades["avg_net"] >= PAPER_MIN_AVG_NET
        criteria.extend([
            {"name": "Paper trades", "current": trades["count"], "target": PAPER_MIN_TRADES,
             "passed": checks["paper_min_trades"]},
            {"name": "Win rate", "current": f"{trades['win_rate']*100:.1f}%",
             "target": f"{PAPER_MIN_WIN_RATE*100:.0f}%", "passed": checks["paper_win_rate"]},
            {"name": "Net P&L", "current": f"£{trades['net_pnl']:.2f}",
             "target": "> £0", "passed": checks["paper_net_pnl"]},
            {"name": "Avg net/trade", "current": f"£{trades['avg_net']:.2f}",
             "target": f"£{PAPER_MIN_AVG_NET:.2f}", "passed": checks["paper_avg_net"]},
        ])
    else:
        checks["paper_data"] = False
        criteria.append({"name": "Paper trades", "current": 0, "target": PAPER_MIN_TRADES, "passed": False})

    if monitor.get("count", 0) > 0:
        checks["monitor_snapshots"] = monitor["count"] >= MONITOR_MIN_SNAPSHOTS
        checks["monitor_edge_freq"] = monitor["edge_6pct_freq"] >= MONITOR_MIN_EDGE_FREQ
        checks["monitor_persistence"] = monitor["edge_persistence_60s"] >= MONITOR_MIN_PERSISTENCE
        checks["monitor_false_edge"] = monitor["false_edge_rate"] <= MONITOR_MAX_FALSE_EDGE
        criteria.extend([
            {"name": "Monitor snapshots", "current": monitor["count"],
             "target": MONITOR_MIN_SNAPSHOTS, "passed": checks["monitor_snapshots"]},
            {"name": "Edge ≥6% freq", "current": f"{monitor['edge_6pct_freq']*100:.2f}%",
             "target": f"{MONITOR_MIN_EDGE_FREQ*100:.0f}%", "passed": checks["monitor_edge_freq"]},
            {"name": "Edge persistence", "current": f"{monitor['edge_persistence_60s']*100:.0f}%",
             "target": f"{MONITOR_MIN_PERSISTENCE*100:.0f}%", "passed": checks["monitor_persistence"]},
            {"name": "False edge rate", "current": f"{monitor['false_edge_rate']*100:.1f}%",
             "target": f"≤{MONITOR_MAX_FALSE_EDGE*100:.0f}%", "passed": checks["monitor_false_edge"]},
        ])
    else:
        checks["monitor_data"] = False
        criteria.append({"name": "Monitor snapshots", "current": 0,
                         "target": MONITOR_MIN_SNAPSHOTS, "passed": False})

    passed = all(v for v in checks.values()) if checks else False
    return {"passed": passed, "checks": checks, "criteria": criteria}


def get_live_matches(monitor_path: Path, max_age_seconds: float = 120.0) -> list[dict]:
    """Return latest snapshot per match from model_monitor.jsonl."""
    import time
    from datetime import datetime, timezone

    records = tail_jsonl(monitor_path, limit=500)
    if not records:
        return []

    now = time.time()
    latest: dict[str, dict] = {}
    for r in records:
        mid = r.get("match_id", "")
        if not mid:
            continue
        ts = _parse_ts(r)
        if ts and now - ts > max_age_seconds:
            continue
        edge = abs(r.get("p1_edge_pct", r.get("edge_pct", 0)))
        latest[mid] = {
            "match_id": mid,
            "tournament": r.get("tournament", ""),
            "p1": r.get("p1", ""),
            "p2": r.get("p2", ""),
            "set_score": r.get("set_score", []),
            "game_score": r.get("game_score", []),
            "point_score": r.get("point_score", []),
            "p1_model_odds": r.get("p1_model_odds_blended", r.get("p1_model_odds", 0)),
            "p1_book_odds": r.get("p1_book_odds", 0),
            "edge_pct": round(edge, 2),
            "surface": r.get("surface", ""),
            "ts": r.get("ts", ""),
        }

    matches = sorted(latest.values(), key=lambda m: -m["edge_pct"])
    return matches
