"""Unit tests for edge decay analysis."""

from pathlib import Path

from monitor.edge_analysis import compute_edge_decay

FIXTURE = Path(__file__).parent / "fixtures" / "sample_monitor.jsonl"


def test_compute_edge_decay_from_fixture():
    result = compute_edge_decay(FIXTURE)
    assert result["edge_events"] == 4
    assert result["matches"] == 2
    assert len(result["decay"]) == 4
    assert result["decay"][0]["horizon_seconds"] == 0
    assert result["decay"][0]["pct_still_above_2"] == 100.0


def test_compute_edge_decay_missing_file(tmp_path):
    result = compute_edge_decay(tmp_path / "missing.jsonl")
    assert "error" in result
    assert result["decay"] == []
