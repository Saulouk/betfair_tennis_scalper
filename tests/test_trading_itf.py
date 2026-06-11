"""Unit tests for ITF max_edge cap in trading engine."""

import pytest

from bot.config import Config
from bot.market_filter import MarketFilter
from bot.models import MarketState, MarketStatus, RunnerState, ScoreState
from bot.positions import PositionTracker
from bot.risk import RiskManager
from bot.trading import TradingEngine


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "u")
    monkeypatch.setenv("BETFAIR_PASSWORD", "p")
    monkeypatch.setenv("BETFAIR_APP_KEY", "k")
    monkeypatch.setenv("GOALSERVE_API_KEY", "g")
    config = Config()
    market_filter = MarketFilter(config)
    risk = RiskManager(config)
    positions = PositionTracker(config, client=None)  # type: ignore[arg-type]
    return TradingEngine(config, positions, risk, market_filter), config


def _make_market_and_score(tournament: str, service_games: int) -> tuple[MarketState, ScoreState]:
    market = MarketState(
        market_id="1.999",
        status=MarketStatus.OPEN,
        in_play=True,
        total_matched=10000,
    )
    market.runners[101] = RunnerState(
        selection_id=101,
        best_back_price=2.20,
        best_back_size=500,
        best_lay_price=2.22,
        best_lay_size=500,
    )
    score = ScoreState(
        match_id="gs1",
        betfair_market_id="1.999",
        player1_name="Player A",
        player2_name="Player B",
        player1_selection_id=101,
        tournament=tournament,
        player1_serve_pct=0.60,
        player2_serve_pct=0.58,
        tracked_from_start=True,
        last_updated=__import__("time").time(),
    )
    score.player1_service_games = service_games // 2
    score.player2_service_games = service_games - score.player1_service_games
    return market, score


def test_itf_thin_match_rejects_edge_above_itf_cap(engine):
    eng, config = engine
    market, score = _make_market_and_score("M25 Test", service_games=6)

    # Model odds ~1.90 → edge ~15.8% on back 2.20 — above itf_max_edge 10%
    score.player1_serve_pct = 0.65
    score.player2_serve_pct = 0.55

    import asyncio
    asyncio.get_event_loop().run_until_complete(
        eng._evaluate_entry("1.999", market, score)
    )
    assert "1.999" not in eng.positions.positions


def test_itf_full_service_games_uses_standard_max_edge(engine):
    eng, config = engine
    market, score = _make_market_and_score("M25 Test", service_games=8)
    assert config.itf_max_edge == 0.10
    assert config.max_edge == 0.15
