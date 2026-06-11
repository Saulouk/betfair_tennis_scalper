#!/usr/bin/env python3
"""Generate a download manifest for Betfair historical data.

Reads market IDs from trades.db or trades.jsonl and outputs a manifest
with links to https://historicdata.betfair.com for manual download.

Usage:
    python3 scripts/download_historical.py
    python3 scripts/download_historical.py --output data/historical/manifest.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HISTORIC_URL = "https://historicdata.betfair.com"


def _markets_from_jsonl(path: Path) -> list[dict]:
    markets: dict[str, dict] = {}
    if not path.exists():
        return []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            t = json.loads(line)
            mid = t.get("market_id", "")
            if mid and mid not in markets:
                markets[mid] = {
                    "market_id": mid,
                    "event_name": t.get("event_name", ""),
                    "tournament": t.get("tournament", ""),
                    "date": t.get("timestamp", "")[:10],
                }
    return list(markets.values())


def _markets_from_sqlite(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        from bot.trade_store import TradeStore
        trades = TradeStore(path).get_recent_trades(10000)
    except Exception:
        return []

    seen: dict[str, dict] = {}
    for t in trades:
        mid = t.get("market_id", "")
        if mid and mid not in seen:
            seen[mid] = {
                "market_id": mid,
                "event_name": t.get("event_name", ""),
                "tournament": t.get("tournament", ""),
                "date": (t.get("timestamp") or "")[:10],
            }
    return list(seen.values())


def build_manifest(trades_jsonl: Path, trades_db: Path) -> dict:
    markets = _markets_from_sqlite(trades_db)
    if not markets:
        markets = _markets_from_jsonl(trades_jsonl)

    entries = []
    for m in markets:
        entries.append({
            **m,
            "download_url": HISTORIC_URL,
            "instructions": (
                f"Search for market {m['market_id']} on historicdata.betfair.com "
                f"({m.get('event_name', 'unknown event')})"
            ),
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "historic_data_url": HISTORIC_URL,
        "market_count": len(entries),
        "markets": entries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate historical download manifest")
    parser.add_argument("--trades", default="trades.jsonl")
    parser.add_argument("--db", default="data/trades.db")
    parser.add_argument("--output", default="data/historical/manifest.json")
    args = parser.parse_args()

    manifest = build_manifest(Path(args.trades), Path(args.db))
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2))

    print(f"Manifest: {manifest['market_count']} markets → {out}")
    if not manifest["markets"]:
        print("No trades found. Run the bot first to populate market IDs.")


if __name__ == "__main__":
    main()
