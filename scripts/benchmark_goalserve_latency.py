#!/usr/bin/env python3
"""Benchmark Goalserve latency advantage from model_monitor.jsonl.

Compares model edge timing vs book odds movement to estimate whether
the $150/month Goalserve feed pays for itself.

Usage:
    python3 scripts/benchmark_goalserve_latency.py data/model_monitor.jsonl
    python3 scripts/benchmark_goalserve_latency.py data/model_monitor.jsonl --output data/latency_report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

# Monthly costs for ROI estimate
GOALSERVE_MONTHLY_USD = 150.0
VPS_MONTHLY_GBP = 6.0
USD_TO_GBP = 0.80
MONTHLY_OPEX_GBP = GOALSERVE_MONTHLY_USD * USD_TO_GBP + VPS_MONTHLY_GBP
DAILY_BREAKEVEN_GBP = MONTHLY_OPEX_GBP / 30.0


def load_jsonl(path: Path) -> list[dict]:
    records = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def analyze_latency(records: list[dict]) -> dict:
    """Analyze edge lead time and reversion speed from monitor snapshots."""
    by_match: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        mid = r.get("match_id", r.get("market_id", "unknown"))
        by_match[mid].append(r)

    edge_lead_times: list[float] = []
    reversion_times: list[float] = []
    edge_opportunities = 0
    profitable_edges = 0

    for snapshots in by_match.values():
        snapshots.sort(key=lambda x: x.get("timestamp", 0))

        in_edge = False
        edge_start = 0.0
        edge_peak = 0.0

        for snap in snapshots:
            ts = snap.get("timestamp", 0)
            edge = abs(snap.get("edge_pct", 0))

            if not in_edge and edge >= 6.0:
                in_edge = True
                edge_start = ts
                edge_peak = edge
                edge_opportunities += 1

            if in_edge:
                edge_peak = max(edge_peak, edge)

                if edge < 2.0:
                    duration = ts - edge_start
                    reversion_times.append(duration)
                    if edge_peak >= 6.0 and duration <= 60:
                        profitable_edges += 1
                    in_edge = False

                # Score update latency proxy: large edge right after score change
                score_changed = snap.get("score_changed", False)
                if score_changed and edge >= 6.0:
                    edge_lead_times.append(edge)

    avg_reversion = (
        sum(reversion_times) / len(reversion_times) if reversion_times else 0.0
    )
    edge_freq = edge_opportunities / len(records) if records else 0.0

    # ROI estimate: assume £0.38 min net per trade at £10 stake, scaled by edge freq
    trades_per_day_est = edge_opportunities * 0.3  # conservative capture rate
    daily_profit_est = trades_per_day_est * 0.38
    monthly_profit_est = daily_profit_est * 30
    roi_ratio = monthly_profit_est / MONTHLY_OPEX_GBP if MONTHLY_OPEX_GBP else 0.0

    return {
        "snapshots": len(records),
        "matches": len(by_match),
        "edge_opportunities": edge_opportunities,
        "edge_frequency": round(edge_freq, 4),
        "profitable_edges_60s": profitable_edges,
        "edge_capture_rate": round(
            profitable_edges / edge_opportunities, 4,
        ) if edge_opportunities else 0.0,
        "avg_reversion_seconds": round(avg_reversion, 1),
        "reversion_samples": len(reversion_times),
        "cost_analysis": {
            "monthly_opex_gbp": round(MONTHLY_OPEX_GBP, 2),
            "daily_breakeven_gbp": round(DAILY_BREAKEVEN_GBP, 2),
            "estimated_trades_per_day": round(trades_per_day_est, 1),
            "estimated_daily_profit_gbp": round(daily_profit_est, 2),
            "estimated_monthly_profit_gbp": round(monthly_profit_est, 2),
            "estimated_roi_ratio": round(roi_ratio, 2),
            "goalserve_justified": roi_ratio >= 1.0,
        },
        "recommendation": _recommendation(roi_ratio, edge_freq, avg_reversion),
    }


def _recommendation(roi: float, edge_freq: float, avg_reversion: float) -> str:
    if roi >= 1.5 and edge_freq >= 0.02:
        return "KEEP — Goalserve cost appears justified by edge frequency and ROI."
    if roi >= 1.0:
        return "MARGINAL — Goalserve pays for itself but with thin margin. Monitor closely."
    if edge_freq < 0.01:
        return "REDUCE COST — Edge frequency too low. Consider cheaper data or wider filters."
    if avg_reversion > 120:
        return "REVIEW STRATEGY — Edges revert slowly (>120s). Scalping may not suit this data."
    return "INSUFFICIENT DATA — Accumulate more monitor snapshots before deciding."


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Goalserve latency ROI")
    parser.add_argument("monitor_file", help="Path to model_monitor.jsonl")
    parser.add_argument("--output", help="Save JSON report to file")
    args = parser.parse_args()

    path = Path(args.monitor_file)
    if not path.exists():
        print(f"ERROR: {path} not found")
        print("Run: python3 live_model_monitor.py")
        sys.exit(1)

    records = load_jsonl(path)
    report = analyze_latency(records)

    print("=== Goalserve Latency & Cost Benchmark ===")
    print(json.dumps(report, indent=2))

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2))
        print(f"\nReport saved to {out}")


if __name__ == "__main__":
    main()
