"""Unit tests for monitor API key authentication."""

import os

import pytest
from fastapi.testclient import TestClient

from monitor.server import app


@pytest.fixture
def client():
    return TestClient(app)


def test_api_accessible_without_key(client, monkeypatch):
    monkeypatch.delenv("MONITOR_API_KEY", raising=False)
    r = client.get("/api/status")
    assert r.status_code == 200


def test_api_rejects_invalid_key(client, monkeypatch):
    monkeypatch.setenv("MONITOR_API_KEY", "secret123")
    r = client.get("/api/status")
    assert r.status_code == 401

    r = client.get("/api/status", headers={"X-API-Key": "secret123"})
    assert r.status_code == 200


def test_static_files_skip_auth(client, monkeypatch):
    monkeypatch.setenv("MONITOR_API_KEY", "secret123")
    r = client.get("/static/style.css")
    assert r.status_code == 200
