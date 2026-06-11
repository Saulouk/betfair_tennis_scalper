"""FastAPI monitor server — REST API, WebSocket, and static dashboard."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from monitor.auth import ApiKeyMiddleware, get_api_key
from monitor.edge_analysis import compute_edge_decay
from monitor.validation import (
    analyze_monitor,
    analyze_trades,
    check_go_live,
    get_live_matches,
    tail_jsonl,
)

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
TRADES_JSONL = ROOT / "trades.jsonl"
TRADES_DB = ROOT / "data" / "trades.db"
MONITOR_JSONL = ROOT / "data" / "model_monitor.jsonl"
BOT_STATE = ROOT / "data" / "bot_state.json"
ALERT_LOG = ROOT / "data" / "alert_log.jsonl"
LOGS_DIR = ROOT / "logs"

app = FastAPI(title="Betfair Tennis Scalper Monitor", version="1.0.0")
app.add_middleware(ApiKeyMiddleware)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_ws_clients: list[WebSocket] = []


def _file_mtime(path: Path) -> float | None:
    if path.exists():
        return path.stat().st_mtime
    return None


def _load_bot_state() -> dict[str, Any]:
    if not BOT_STATE.exists():
        return {}
    try:
        return json.loads(BOT_STATE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _get_trades(limit: int = 50) -> list[dict]:
    if TRADES_DB.exists():
        try:
            from bot.trade_store import TradeStore
            return TradeStore(TRADES_DB).get_recent_trades(limit)
        except Exception:
            pass
    return list(reversed(tail_jsonl(TRADES_JSONL, limit=limit)))


def _check_ws_auth(ws: WebSocket) -> bool:
    api_key = get_api_key()
    if not api_key:
        return True
    provided = ws.headers.get("x-api-key") or ws.query_params.get("key")
    return provided == api_key


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
async def api_status() -> dict[str, Any]:
    bot_state = _load_bot_state()
    return {
        "server_time": datetime.now(timezone.utc).isoformat(),
        "bot_state_age_seconds": _state_age(bot_state),
        "bot_running": BOT_STATE.exists() and _state_age(bot_state) is not None and _state_age(bot_state) < 10,
        "files": {
            "trades_jsonl": _file_mtime(TRADES_JSONL),
            "trades_db": _file_mtime(TRADES_DB),
            "model_monitor": _file_mtime(MONITOR_JSONL),
            "bot_state": _file_mtime(BOT_STATE),
        },
        "mode": bot_state.get("mode", "unknown"),
        "auth_enabled": bool(get_api_key()),
    }


def _state_age(state: dict) -> float | None:
    ts = state.get("timestamp")
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return time.time() - dt.timestamp()
    except ValueError:
        return None


@app.get("/api/trades")
async def api_trades(limit: int = 50) -> dict[str, Any]:
    trades = _get_trades(limit)
    return {"trades": trades, "count": len(trades)}


@app.get("/api/summary/daily")
async def api_summary_daily() -> dict[str, Any]:
    if TRADES_DB.exists():
        try:
            from bot.trade_store import TradeStore
            store = TradeStore(TRADES_DB)
            today = store.get_today_summary()
            series = store.get_daily_pnl_series(30)
            return {"today": today, "series": series, "source": "sqlite"}
        except Exception:
            pass

    trades = analyze_trades(TRADES_JSONL)
    return {
        "today": {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "total_trades": trades.get("count", 0),
            "net_pnl": trades.get("net_pnl", 0),
            "win_rate": trades.get("win_rate", 0),
        },
        "series": [],
        "source": "jsonl",
        **trades,
    }


@app.get("/api/matches/live")
async def api_matches_live() -> dict[str, Any]:
    bot_state = _load_bot_state()
    if bot_state.get("active_matches"):
        return {"matches": bot_state["active_matches"], "source": "bot_state"}

    matches = get_live_matches(MONITOR_JSONL)
    return {"matches": matches, "source": "model_monitor"}


@app.get("/api/positions")
async def api_positions() -> dict[str, Any]:
    bot_state = _load_bot_state()
    return {
        "positions": bot_state.get("open_positions", []),
        "total_exposure": bot_state.get("total_exposure", 0),
        "daily_pnl": bot_state.get("daily_pnl", 0),
        "win_rate": bot_state.get("win_rate", 0),
        "kill_switch_active": bot_state.get("kill_switch_active", False),
        "mode": bot_state.get("mode", "unknown"),
    }


@app.get("/api/rejections")
async def api_rejections() -> dict[str, Any]:
    bot_state = _load_bot_state()
    rejections = bot_state.get("rejections", {})
    return {
        "market_filter": rejections.get("market_filter", {}),
        "risk": rejections.get("risk", {}),
    }


@app.get("/api/validation")
async def api_validation() -> dict[str, Any]:
    trades = analyze_trades(TRADES_JSONL)
    if TRADES_DB.exists():
        try:
            from bot.trade_store import TradeStore
            store = TradeStore(TRADES_DB)
            db_trades = store.get_recent_trades(10000)
            if db_trades:
                wins = sum(1 for t in db_trades if t.get("net_profit", 0) > 0)
                trades = {
                    "count": len(db_trades),
                    "wins": wins,
                    "win_rate": wins / len(db_trades),
                    "net_pnl": round(sum(t.get("net_profit", 0) for t in db_trades), 2),
                    "avg_net": round(sum(t.get("net_profit", 0) for t in db_trades) / len(db_trades), 4),
                }
        except Exception:
            pass

    monitor = analyze_monitor(MONITOR_JSONL)
    go_live = check_go_live(trades, monitor)
    return {"trades": trades, "monitor": monitor, "go_live": go_live}


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    bot_state = _load_bot_state()
    health = bot_state.get("health", {})
    monitor_lines = 0
    if MONITOR_JSONL.exists():
        with MONITOR_JSONL.open() as f:
            for _ in f:
                monitor_lines += 1

    latest_ts = None
    records = tail_jsonl(MONITOR_JSONL, limit=1)
    if records:
        latest_ts = records[-1].get("ts", records[-1].get("timestamp"))

    return {
        "bot": health,
        "monitor_lines": monitor_lines,
        "monitor_latest_ts": latest_ts,
        "bot_state_age_seconds": _state_age(bot_state),
        "stream_connected": health.get("stream_connected", False),
        "goalserve_seconds_since_success": health.get("goalserve_seconds_since_success"),
    }


@app.get("/api/pnl/chart")
async def api_pnl_chart(days: int = 30) -> dict[str, Any]:
    if not TRADES_DB.exists():
        return {"series": [], "equity": [], "source": "none"}
    try:
        from bot.trade_store import TradeStore
        store = TradeStore(TRADES_DB)
        return {
            "series": store.get_daily_pnl_series(days),
            "equity": store.get_equity_curve(days),
            "source": "sqlite",
        }
    except Exception:
        return {"series": [], "equity": [], "source": "error"}


@app.get("/api/edge-decay")
async def api_edge_decay() -> dict[str, Any]:
    return compute_edge_decay(MONITOR_JSONL)


@app.get("/api/alerts")
async def api_alerts(limit: int = 20) -> dict[str, Any]:
    bot_state = _load_bot_state()
    alerts = bot_state.get("recent_alerts", [])
    if alerts:
        return {"alerts": alerts[-limit:], "source": "bot_state"}

    if ALERT_LOG.exists():
        records = tail_jsonl(ALERT_LOG, limit=limit)
        return {"alerts": records, "source": "alert_log"}

    return {"alerts": [], "source": "none"}


@app.get("/api/slippage")
async def api_slippage() -> dict[str, Any]:
    if not TRADES_DB.exists():
        return {"stats": {}, "recent": [], "source": "none"}
    try:
        from bot.trade_store import TradeStore
        store = TradeStore(TRADES_DB)
        recent = store.get_recent_trades(20)
        slip_trades = [
            {
                "event_name": t.get("event_name"),
                "side": t.get("side"),
                "signal_price": t.get("signal_price"),
                "fill_price": t.get("fill_price") or t.get("entry_odds"),
                "slippage_ticks": t.get("slippage_ticks", 0),
                "timestamp": t.get("timestamp"),
            }
            for t in recent
            if t.get("slippage_ticks", 0) > 0 or t.get("signal_price")
        ]
        return {
            "stats": store.get_slippage_stats(),
            "recent": slip_trades[:10],
            "source": "sqlite",
        }
    except Exception:
        return {"stats": {}, "recent": [], "source": "error"}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    if not _check_ws_auth(ws):
        await ws.close(code=1008)
        return

    await ws.accept()
    _ws_clients.append(ws)
    try:
        while True:
            bot_state = _load_bot_state()
            payload = {
                "type": "snapshot",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "bot_state": bot_state,
                "trades_count": len(_get_trades(5)),
            }
            await ws.send_json(payload)
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass
    finally:
        if ws in _ws_clients:
            _ws_clients.remove(ws)


async def _broadcast_loop() -> None:
    while True:
        if _ws_clients:
            bot_state = _load_bot_state()
            payload = {
                "type": "snapshot",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "bot_state": bot_state,
            }
            dead: list[WebSocket] = []
            for ws in _ws_clients:
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                _ws_clients.remove(ws)
        await asyncio.sleep(1.0)


@app.on_event("startup")
async def startup() -> None:
    asyncio.create_task(_broadcast_loop())


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Betfair scalper monitor dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    api_key = os.environ.get("MONITOR_API_KEY", "")
    if api_key:
        log_msg = "API key auth enabled"
    else:
        log_msg = "No API key — bind to localhost recommended"

    print(f"Starting monitor on http://{args.host}:{args.port} ({log_msg})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
