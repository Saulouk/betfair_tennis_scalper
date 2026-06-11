"""Unit tests for risk manager and config profit math."""

import os

import pytest

from bot.config import Config
from bot.risk import RiskManager


@pytest.fixture
def paper_config(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "test")
    monkeypatch.setenv("BETFAIR_PASSWORD", "test")
    monkeypatch.setenv("BETFAIR_APP_KEY", "test")
    monkeypatch.setenv("GOALSERVE_API_KEY", "test")
    return Config()


@pytest.fixture
def live_config(monkeypatch):
    monkeypatch.setenv("ENV", "live")
    monkeypatch.setenv("BETFAIR_USERNAME", "test")
    monkeypatch.setenv("BETFAIR_PASSWORD", "test")
    monkeypatch.setenv("BETFAIR_APP_KEY", "test")
    monkeypatch.setenv("GOALSERVE_API_KEY", "test")
    return Config()


def test_paper_min_net_profit_allows_small_stakes(paper_config):
    assert paper_config.effective_min_net_profit(2.0) == 0.01


def test_live_min_net_profit_keeps_floor(live_config):
    assert live_config.effective_min_net_profit(50.0) == 0.38


def test_min_stake_for_live_profit(live_config):
    # At 6% edge, 5% commission: stake ≈ 0.38 / (0.06 * 0.95) ≈ 6.67
    min_stake = live_config.min_stake_for_live_profit()
    assert min_stake >= 6.5


def test_calculate_stake_respects_phase_max(paper_config):
    risk = RiskManager(paper_config)
    risk.float_balance = 10000.0
    stake = risk.calculate_stake()
    assert stake == paper_config.phase_max_stake


def test_calculate_stake_halved_on_inference(paper_config):
    risk = RiskManager(paper_config)
    risk.float_balance = 1000.0
    normal = risk.calculate_stake(is_inference=False)
    inference = risk.calculate_stake(is_inference=True)
    assert inference == pytest.approx(normal * 0.5, abs=0.01)


def test_calculate_stake_halved_on_default_serve(paper_config):
    risk = RiskManager(paper_config)
    risk.float_balance = 1000.0
    normal = risk.calculate_stake(uses_default_serve=False)
    default = risk.calculate_stake(uses_default_serve=True)
    assert default == pytest.approx(normal * 0.5, abs=0.01)


def test_check_trade_rejects_kill_switch(paper_config):
    risk = RiskManager(paper_config)
    risk.kill_switch_active = True
    approved, reason = risk.check_trade(2.0, 0.0, 0.0)
    assert not approved
    assert reason == "kill_switch_active"


def test_check_trade_rejects_exposure(paper_config):
    risk = RiskManager(paper_config)
    approved, reason = risk.check_trade(
        stake=2.0,
        market_exposure=199.0,
        portfolio_exposure=0.0,
    )
    assert not approved
    assert reason == "market_exposure_exceeded"


def test_stake_reduced_on_daily_loss(paper_config):
    risk = RiskManager(paper_config)
    risk.daily_pnl = -80.0
    assert risk.is_stake_reduced
