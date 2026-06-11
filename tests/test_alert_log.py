"""Unit tests for alert ring buffer."""

import json

from bot.alert_log import AlertRingBuffer


def test_alert_ring_buffer_add_and_recent(tmp_path, monkeypatch):
    log_file = tmp_path / "alerts.jsonl"
    monkeypatch.setattr("bot.alert_log.ALERT_LOG_FILE", log_file)

    buf = AlertRingBuffer(max_size=3)
    buf.add("info", "started")
    buf.add("warning", "stream down")
    buf.add("info", "reconnected")

    recent = buf.recent(2)
    assert len(recent) == 2
    assert recent[-1]["message"] == "reconnected"
    assert recent[-1]["level"] == "info"

    lines = log_file.read_text().strip().splitlines()
    assert len(lines) == 3
    assert json.loads(lines[0])["message"] == "started"
