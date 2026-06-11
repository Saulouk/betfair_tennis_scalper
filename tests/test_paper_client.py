"""Unit tests for paper trading fill simulation."""

import pytest

from bot.betfair_client import PaperBetfairClient
from bot.config import Config
from bot.models import MarketState, RunnerState


@pytest.fixture
def paper_client(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "test")
    monkeypatch.setenv("BETFAIR_PASSWORD", "test")
    monkeypatch.setenv("BETFAIR_APP_KEY", "test")
    monkeypatch.setenv("GOALSERVE_API_KEY", "test")
    config = Config()
    client = PaperBetfairClient(config)
    return client


def test_simulate_back_fill_with_slippage(paper_client):
    market = MarketState(market_id="1.234")
    market.runners[123] = RunnerState(
        selection_id=123,
        best_back_price=2.00,
        best_back_size=50.0,
        best_lay_price=2.02,
        best_lay_size=50.0,
    )
    paper_client.set_markets({"1.234": market})

    instruction = {
        "selectionId": 123,
        "side": "BACK",
        "limitOrder": {"price": 2.04, "size": 10.0},  # limit above slipped fill
    }
    fill_price, fill_size = paper_client._simulate_fill("1.234", instruction)

    assert fill_size == 10.0
    assert fill_price == 2.02  # 1 tick adverse slippage from 2.00


def test_simulate_lay_fill_with_slippage(paper_client):
    market = MarketState(market_id="1.234")
    market.runners[123] = RunnerState(
        selection_id=123,
        best_back_price=2.00,
        best_back_size=50.0,
        best_lay_price=2.02,
        best_lay_size=50.0,
    )
    paper_client.set_markets({"1.234": market})

    instruction = {
        "selectionId": 123,
        "side": "LAY",
        "limitOrder": {"price": 2.00, "size": 10.0},  # limit below slipped fill
    }
    fill_price, fill_size = paper_client._simulate_fill("1.234", instruction)

    assert fill_size == 10.0
    assert fill_price == 2.00  # 1 tick adverse slippage from 2.02


def test_limit_not_filled_if_slippage_exceeds_limit(paper_client):
    market = MarketState(market_id="1.234")
    market.runners[123] = RunnerState(
        selection_id=123,
        best_back_price=2.00,
        best_back_size=50.0,
    )
    paper_client.set_markets({"1.234": market})

    instruction = {
        "selectionId": 123,
        "side": "BACK",
        "limitOrder": {"price": 2.00, "size": 10.0},
    }
    # With 1 tick slippage from 2.00, fill at 2.02 > limit 2.00 → no fill
    fill_price, fill_size = paper_client._simulate_fill("1.234", instruction)
    assert fill_size == 0.0
    assert fill_price == 2.00
