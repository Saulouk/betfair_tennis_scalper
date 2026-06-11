"""Edge decay analysis from model_monitor.jsonl."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HORIZONS = [0, 10, 30, 60]
PERSISTENCE_THRESHOLD = 2.0
EDGE_EVENT_THRESHOLD = 6.0


def _parse_ts(record: dict) -> float:
    ts = record.get("timestamp")
    if isinstance(ts, (int, float)):
        return float(ts)
    raw = record.get("ts", "")
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0
    return 0.0


def _edge_pct(record: dict) -> float:
    return abs(record.get("p1_edge_pct", record.get("edge_pct", 0)))


def compute_edge_decay(path: Path) -> dict:
    """Compute aggregate edge decay at 0/10/30/60 second horizons."""
    if not path.exists():
        return {"error": f"No data at {path}", "horizons": HORIZONS, "decay": []}

    by_match: dict[str, list[dict]] = defaultdict(list)
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            mid = r.get("match_id", "")
            if mid:
                by_match[mid].append(r)

    horizon_counts = {h: 0 for h in HORIZONS}
    total_events = 0

    for snapshots in by_match.values():
        snapshots.sort(key=_parse_ts)
        for i, snap in enumerate(snapshots):
            if _edge_pct(snap) < EDGE_EVENT_THRESHOLD:
                continue
            total_events += 1
            t0 = _parse_ts(snap)
            for horizon in HORIZONS:
                target_edge = None
                for j in range(i, len(snapshots)):
                    t1 = _parse_ts(snapshots[j])
                    if t1 - t0 > horizon + 5:
                        break
                    if t1 - t0 >= horizon - 1:
                        target_edge = _edge_pct(snapshots[j])
                        break
                if target_edge is not None and target_edge >= PERSISTENCE_THRESHOLD:
                    horizon_counts[horizon] += 1

    decay = []
    for h in HORIZONS:
        pct = round(horizon_counts[h] / total_events * 100, 1) if total_events else 0.0
        decay.append({"horizon_seconds": h, "pct_still_above_2": pct, "count": horizon_counts[h]})

    return {
        "edge_events": total_events,
        "horizons": HORIZONS,
        "decay": decay,
        "matches": len(by_match),
    }
