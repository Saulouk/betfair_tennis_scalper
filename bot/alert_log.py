"""In-memory alert ring buffer persisted to data/alert_log.jsonl."""

from __future__ import annotations

import json
import logging
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ALERT_LOG_FILE = Path("data/alert_log.jsonl")
MAX_ALERTS = 50


class AlertRingBuffer:
    def __init__(self, max_size: int = MAX_ALERTS) -> None:
        self._alerts: deque[dict[str, Any]] = deque(maxlen=max_size)

    def add(self, level: str, message: str, source: str = "bot") -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "message": message,
            "source": source,
        }
        self._alerts.append(entry)
        try:
            ALERT_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with ALERT_LOG_FILE.open("a") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as e:
            log.warning("Failed to persist alert: %s", e)

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        return list(self._alerts)[-limit:]


alert_buffer = AlertRingBuffer()
