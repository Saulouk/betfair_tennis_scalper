"""Publishes live bot state to data/bot_state.json for the monitor dashboard."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .alert_log import alert_buffer
from .probability import calculate_player1_win_prob

if TYPE_CHECKING:
    from .main import Bot

log = logging.getLogger(__name__)

STATE_FILE = Path("data/bot_state.json")
PUBLISH_INTERVAL = 1.0


class BotStatePublisher:
    """Writes atomic JSON snapshots of bot state every second."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot
        self._running = False

    async def start(self) -> None:
        self._running = True
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        log.info("State publisher started — writing to %s", STATE_FILE)
        while self._running:
            try:
                snapshot = self._build_snapshot()
                self._write_atomic(snapshot)
            except Exception as e:
                log.error("State publish error: %s", e)
            await asyncio.sleep(PUBLISH_INTERVAL)

    def stop(self) -> None:
        self._running = False

    def _build_snapshot(self) -> dict[str, Any]:
        bot = self._bot
        config = bot.config
        now = datetime.now(timezone.utc).isoformat()

        open_positions = []
        for market_id, pos in bot.positions.positions.items():
            market = bot.stream.markets.get(market_id)
            unrealized = 0.0
            current_price = 0.0
            if market:
                runner = market.runners.get(pos.selection_id)
                if runner:
                    if pos.side.value == "BACK":
                        current_price = runner.best_lay_price
                        if current_price > 0:
                            unrealized = pos.stake * (pos.entry_odds - current_price) / pos.entry_odds
                    else:
                        current_price = runner.best_back_price
                        if current_price > 0:
                            unrealized = pos.stake * (current_price - pos.entry_odds) / pos.entry_odds

            open_positions.append({
                "market_id": market_id,
                "event_name": pos.event_name,
                "side": pos.side.value,
                "stake": pos.stake,
                "entry_odds": pos.entry_odds,
                "current_odds": current_price,
                "hold_seconds": round(pos.hold_seconds, 1),
                "unrealized_pnl": round(unrealized, 2),
                "edge_at_entry": round(pos.edge_at_entry * 100, 2),
            })

        active_matches = []
        for match_id, score in bot.goalserve.scores.items():
            if not score.betfair_market_id:
                continue
            market = bot.stream.markets.get(score.betfair_market_id)
            market_odds = 0.0
            rejection = ""
            edge_pct = 0.0
            model_odds = 0.0

            if market and score.player1_selection_id:
                runner = market.runners.get(score.player1_selection_id)
                if runner and runner.best_back_price > 0:
                    market_odds = runner.best_back_price
                    try:
                        _, model_odds = calculate_player1_win_prob(score)
                        if model_odds > 0:
                            edge_pct = abs(market_odds - model_odds) / model_odds * 100
                    except Exception:
                        pass
                    passes, reason = bot.market_filter.qualifies(
                        market, score, score.player1_selection_id,
                    )
                    if not passes:
                        rejection = reason

            active_matches.append({
                "match_id": match_id,
                "market_id": score.betfair_market_id,
                "tournament": score.tournament,
                "p1": score.player1_name,
                "p2": score.player2_name,
                "set_score": list(score.set_score),
                "game_score": list(score.game_score),
                "point_score": list(score.point_score),
                "model_odds": round(model_odds, 3),
                "market_odds": round(market_odds, 3),
                "edge_pct": round(edge_pct, 2),
                "rejection": rejection,
                "tracked_from_start": score.tracked_from_start,
                "history_reconstructed": score.history_reconstructed,
                "service_games": score.player1_service_games + score.player2_service_games,
            })

        active_matches.sort(key=lambda m: -m["edge_pct"])

        return {
            "timestamp": now,
            "mode": config.env,
            "daily_pnl": round(bot.risk.daily_pnl, 2),
            "win_rate": round(bot.risk.win_rate, 4),
            "kill_switch_active": bot.risk.kill_switch_active,
            "float_balance": round(bot.risk.float_balance, 2),
            "total_exposure": round(bot.positions.total_exposure, 2),
            "open_positions": open_positions,
            "active_matches": active_matches,
            "rejections": {
                "market_filter": dict(bot.market_filter.rejections),
                "risk": dict(bot.risk.rejections),
            },
            "health": {
                "stream_connected": bot.stream.is_connected,
                "goalserve_seconds_since_success": round(
                    bot.goalserve.seconds_since_success, 1,
                ) if bot.goalserve.last_success else None,
                "goalserve_degraded": bot.goalserve.is_degraded,
                "active_matches_count": len(bot.goalserve.scores),
                "mapped_matches_count": sum(
                    1 for s in bot.goalserve.scores.values() if s.betfair_market_id
                ),
            },
            "recent_alerts": alert_buffer.recent(10),
        }

    @staticmethod
    def _write_atomic(data: dict[str, Any]) -> None:
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, STATE_FILE)
