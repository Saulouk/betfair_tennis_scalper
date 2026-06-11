"""Unit tests for ITF-relaxed service game filter."""

import pytest

from bot.config import Config
from bot.market_filter import MarketFilter
from bot.models import MarketState, MarketStatus, RunnerState, ScoreState


@pytest.fixture
def filt(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "u")
    monkeypatch.setenv("BETFAIR_PASSWORD", "p")
    monkeypatch.setenv("BETFAIR_APP_KEY", "k")
    monkeypatch.setenv("GOALSERVE_API_KEY", "g")
    return MarketFilter(Config())


def test_itf_requires_fewer_service_games(filt):
    assert filt._min_service_games("M25 Santa Margherita") == 4


def test_atp_requires_full_service_games(filt):
    assert filt._min_service_games("ATP Bucharest") == 8
