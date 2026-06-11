"""Unit tests for configuration loading."""

import pytest

from bot.config import Config, _env_required


def test_env_required_raises_in_live(monkeypatch):
    monkeypatch.setenv("ENV", "live")
    monkeypatch.delenv("MISSING_KEY", raising=False)
    with pytest.raises(KeyError):
        _env_required("MISSING_KEY")


def test_env_required_allows_empty_in_paper(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.delenv("MISSING_KEY", raising=False)
    assert _env_required("MISSING_KEY") == ""


def test_paper_mode_flag(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "u")
    monkeypatch.setenv("BETFAIR_PASSWORD", "p")
    monkeypatch.setenv("BETFAIR_APP_KEY", "k")
    monkeypatch.setenv("GOALSERVE_API_KEY", "g")
    config = Config()
    assert config.is_paper


def test_surface_defaults_present(monkeypatch):
    monkeypatch.setenv("ENV", "paper")
    monkeypatch.setenv("BETFAIR_USERNAME", "u")
    monkeypatch.setenv("BETFAIR_PASSWORD", "p")
    monkeypatch.setenv("BETFAIR_APP_KEY", "k")
    monkeypatch.setenv("GOALSERVE_API_KEY", "g")
    config = Config()
    assert "hard" in config.surface_defaults
    assert config.surface_defaults["hard"] > 0.5
