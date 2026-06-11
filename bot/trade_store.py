"""SQLite trade storage for queryable history and dashboard charts."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import TradeLog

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
    signal_price REAL,
    fill_price REAL,
    slippage_ticks INTEGER DEFAULT 0,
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

_MIGRATIONS = [
    "ALTER TABLE trades ADD COLUMN signal_price REAL",
    "ALTER TABLE trades ADD COLUMN fill_price REAL",
    "ALTER TABLE trades ADD COLUMN slippage_ticks INTEGER DEFAULT 0",
]


class TradeStore:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(_SCHEMA)
            existing = {row[1] for row in conn.execute("PRAGMA table_info(trades)")}
            for sql in _MIGRATIONS:
                col = sql.split("ADD COLUMN ")[1].split()[0]
                if col not in existing:
                    try:
                        conn.execute(sql)
                    except sqlite3.OperationalError:
                        pass

    def insert_trade(self, entry: TradeLog) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO trades (
                    timestamp, trade_id, market_id, selection_id, event_name,
                    tournament, surface, side, entry_odds, signal_price,
                    fill_price, slippage_ticks, exit_odds, stake,
                    gross_profit, commission, net_profit, hold_seconds,
                    exit_reason, model_odds, market_odds, edge_pct,
                    score_at_entry, model_state_age_seconds, score_source, paper_trade
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    entry.timestamp, entry.trade_id, entry.market_id,
                    entry.selection_id, entry.event_name, entry.tournament,
                    entry.surface, entry.side, entry.entry_odds,
                    entry.signal_price, entry.fill_price, entry.slippage_ticks,
                    entry.exit_odds, entry.stake, entry.gross_profit,
                    entry.commission, entry.net_profit, entry.hold_seconds,
                    entry.exit_reason, entry.model_odds, entry.market_odds,
                    entry.edge_pct, entry.score_at_entry,
                    entry.model_state_age_seconds, entry.score_source,
                    1 if entry.paper_trade else 0,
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

    def get_equity_curve(self, days: int = 30) -> list[dict[str, Any]]:
        """Cumulative net P&L over trades ordered by timestamp."""
        cutoff = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                """SELECT timestamp, net_profit
                   FROM trades
                   WHERE date(timestamp) >= date(?, '-' || ? || ' days')
                   ORDER BY timestamp ASC""",
                (cutoff, days),
            ).fetchall()

        cumulative = 0.0
        curve: list[dict[str, Any]] = []
        for ts, net in rows:
            cumulative += net or 0
            curve.append({
                "timestamp": ts,
                "cumulative_pnl": round(cumulative, 2),
            })
        return curve

    def get_slippage_stats(self) -> dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                """SELECT COUNT(*) as total,
                          AVG(slippage_ticks) as avg_slip,
                          MAX(slippage_ticks) as max_slip,
                          SUM(CASE WHEN slippage_ticks > 0 THEN 1 ELSE 0 END) as with_slip
                   FROM trades WHERE slippage_ticks IS NOT NULL"""
            ).fetchone()
        total = row[0] or 0
        return {
            "total_trades": total,
            "avg_slippage_ticks": round(row[1] or 0, 2),
            "max_slippage_ticks": int(row[2] or 0),
            "trades_with_slippage": int(row[3] or 0),
        }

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
