"""Unit tests for mid-match history reconstruction."""

import pytest

from bot.config import Config
from bot.goalserve import GoalservePoller
from bot.models import ScoreState


@pytest.fixture
def poller(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "u")
    monkeypatch.setenv("BETFAIR_PASSWORD", "p")
    monkeypatch.setenv("BETFAIR_APP_KEY", "k")
    monkeypatch.setenv("GOALSERVE_API_KEY", "g")
    return GoalservePoller(Config())


def test_reconstruct_from_set_stats(poller):
    state = ScoreState(
        match_id="m1",
        player1_name="A",
        player2_name="B",
        tracked_from_start=False,
    )
    stats = {
        "s1": {"name": "S1", "home": 6, "away": 4},
        "s2": {"name": "S2", "home": 2, "away": 3},
    }
    poller._reconstruct_match_history(stats, state)

    assert state.history_reconstructed
    assert state.tracked_from_start
    assert state.player1_service_games == 8  # 6 + 2
    assert state.player2_service_games == 7  # 4 + 3
    assert state.player1_service_holds > 0


def test_reconstruct_skips_insufficient_games(poller):
    state = ScoreState(match_id="m2", tracked_from_start=False)
    stats = {"s1": {"name": "S1", "home": 1, "away": 1}}
    poller._reconstruct_match_history(stats, state)
    assert not state.history_reconstructed
