"""SQLite trade storage for queryable history and dashboard charts."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import ExitReason, Position, TradeLog

log = logging.getLogger(__name__)

DB_PATH = Path("data/trades.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    market_id TEXT,
    selection_id INTEGER,
    event_name TEXT,
    tournament TEXT,
    surface TEXT,
    side TEXT,
    entry_odds REAL,
    exit_odds REAL,
    stake REAL,
    gross_profit REAL,
    commission REAL,
    net_profit REAL,
    hold_seconds REAL,
    exit_reason TEXT,
    model_odds REAL,
    market_odds REAL,
    edge_pct REAL,
    score_at_entry TEXT,
    model_state_age_seconds REAL,
    score_source TEXT,
    paper_trade INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_trades_timestamp ON trades(timestamp);
CREATE INDEX IF NOT EXISTS idx_trades_market ON trades(market_id);
"""


class TradeStore:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(_SCHEMA)

    def insert_trade(self, entry: TradeLog) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO trades (
                    timestamp, trade_id, market_id, selection_id, event_name,
                    tournament, surface, side, entry_odds, exit_odds, stake,
                    gross_profit, commission, net_profit, hold_seconds,
                    exit_reason, model_odds, market_odds, edge_pct,
                    score_at_entry, model_state_age_seconds, score_source, paper_trade
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    entry.timestamp, entry.trade_id, entry.market_id,
                    entry.selection_id, entry.event_name, entry.tournament,
                    entry.surface, entry.side, entry.entry_odds, entry.exit_odds,
                    entry.stake, entry.gross_profit, entry.commission,
                    entry.net_profit, entry.hold_seconds, entry.exit_reason,
                    entry.model_odds, entry.market_odds, entry.edge_pct,
                    entry.score_at_entry, entry.model_state_age_seconds,
                    entry.score_source, 1 if entry.paper_trade else 0,
                ),
            )

    def get_recent_trades(self, limit: int = 50) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_daily_pnl_series(self, days: int = 30) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                """SELECT date(timestamp) as day,
                          SUM(net_profit) as net_pnl,
                          COUNT(*) as trades,
                          SUM(CASE WHEN net_profit > 0 THEN 1 ELSE 0 END) as wins
                   FROM trades
                   GROUP BY date(timestamp)
                   ORDER BY day DESC
                   LIMIT ?""",
                (days,),
            ).fetchall()
        return [
            {"day": r[0], "net_pnl": round(r[1], 2), "trades": r[2], "wins": r[3]}
            for r in reversed(rows)
        ]

    def get_today_summary(self) -> dict[str, Any]:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                """SELECT COUNT(*) as total,
                          SUM(net_profit) as net_pnl,
                          SUM(CASE WHEN net_profit > 0 THEN 1 ELSE 0 END) as wins
                   FROM trades WHERE date(timestamp) = ?""",
                (today,),
            ).fetchone()
        total = row[0] or 0
        return {
            "date": today,
            "total_trades": total,
            "net_pnl": round(row[1] or 0, 2),
            "win_rate": round((row[2] or 0) / total, 4) if total else 0.0,
        }

    def count(self) -> int:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT COUNT(*) FROM trades").fetchone()
        return row[0] if row else 0
