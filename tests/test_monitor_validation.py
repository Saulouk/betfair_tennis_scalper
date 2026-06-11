"""Unit tests for monitor validation helpers."""

from pathlib import Path

from monitor.validation import analyze_trades, check_go_live, get_live_matches


def test_analyze_trades_fixture():
    path = Path("tests/fixtures/sample_trades.jsonl")
    result = analyze_trades(path)
    assert result["count"] == 4
    assert result["win_rate"] == 0.75


def test_check_go_live_with_fixtures():
    trades = analyze_trades(Path("tests/fixtures/sample_trades.jsonl"))
    from monitor.validation import analyze_monitor
    monitor = analyze_monitor(Path("tests/fixtures/sample_monitor.jsonl"))
    result = check_go_live(trades, monitor)
    assert "criteria" in result
    assert len(result["criteria"]) > 0


def test_get_live_matches_empty():
    assert get_live_matches(Path("nonexistent.jsonl")) == []
