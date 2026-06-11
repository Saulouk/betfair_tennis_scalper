#!/usr/bin/env python3
"""Batch backtest runner for multiple Betfair historical files.

Usage:
    python3 scripts/run_backtest_batch.py data/historical/
    python3 scripts/run_backtest_batch.py data/historical/ --min-matches 20
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKTEST_SCRIPT = ROOT / "backtest_match.py"
DOWNLOAD_SCRIPT = ROOT / "scripts" / "download_historical.py"
MODEL_TAPE = ROOT / "data" / "model_tape.jsonl"


def find_historical_files(directory: Path) -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.bz2", "*.tar.bz2"):
        files.extend(directory.rglob(pattern))
    return sorted(files)


def run_single(path: Path) -> dict | None:
    cmd = [sys.executable, str(BACKTEST_SCRIPT), str(path)]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120, cwd=ROOT,
        )
    except subprocess.TimeoutExpired:
        return {"file": str(path), "error": "timeout"}

    if result.returncode != 0:
        return {"file": str(path), "error": result.stderr.strip() or "failed"}

    # Parse summary lines from backtest_match.py stdout
    trades = 0
    net_pnl = 0.0
    wins = 0
    for line in result.stdout.splitlines():
        if "Total trades:" in line:
            trades = int(line.split(":")[-1].strip())
        elif "Net P&L:" in line:
            net_pnl = float(line.split("£")[-1].strip())
        elif "Win rate:" in line:
            pct = line.split(":")[-1].strip().replace("%", "")
            wins = int(trades * float(pct) / 100) if trades else 0

    return {
        "file": path.name,
        "trades": trades,
        "wins": wins,
        "win_rate": round(wins / trades, 4) if trades else 0.0,
        "net_pnl": round(net_pnl, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch backtest runner")
    parser.add_argument("directory", help="Directory with .bz2 historical files")
    parser.add_argument("--min-matches", type=int, default=1)
    parser.add_argument("--output", default="data/backtest_summary.json")
    parser.add_argument(
        "--auto-download",
        action="store_true",
        help="Generate historical download manifest before backtesting",
    )
    args = parser.parse_args()

    if args.auto_download:
        manifest_cmd = [
            sys.executable, str(DOWNLOAD_SCRIPT),
            "--output", "data/historical/manifest.json",
        ]
        print("Generating download manifest...")
        subprocess.run(manifest_cmd, cwd=ROOT, check=False)

    directory = Path(args.directory)
    if not directory.exists():
        print(f"ERROR: {directory} not found")
        sys.exit(1)

    if not MODEL_TAPE.exists():
        print(f"WARNING: {MODEL_TAPE} not found — run bot in paper mode first")
        print("Backtests will only work for matches with model tape data.")

    files = find_historical_files(directory)
    if not files:
        print(f"No .bz2 files found in {directory}")
        sys.exit(1)

    results = []
    for f in files:
        print(f"Backtesting {f.name}...")
        r = run_single(f)
        if r:
            results.append(r)
            if "error" not in r:
                print(f"  → {r['trades']} trades, net £{r['net_pnl']:.2f}")

    successful = [r for r in results if "error" not in r and r.get("trades", 0) > 0]
    total_trades = sum(r.get("trades", 0) for r in successful)
    total_wins = sum(r.get("wins", 0) for r in successful)
    total_pnl = sum(r.get("net_pnl", 0) for r in successful)

    summary = {
        "files_attempted": len(files),
        "matches_with_trades": len(successful),
        "total_trades": total_trades,
        "combined_win_rate": round(total_wins / total_trades, 4) if total_trades else 0.0,
        "combined_net_pnl": round(total_pnl, 2),
        "min_matches_required": args.min_matches,
        "passes_min_matches": len(successful) >= args.min_matches,
        "results": results,
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2))

    print("\n=== Batch Summary ===")
    print(json.dumps(summary, indent=2))

    if len(successful) < args.min_matches:
        print(f"\nFAIL: Need {args.min_matches} matches, got {len(successful)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
