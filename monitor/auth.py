"""API key authentication for the monitor server."""

from __future__ import annotations

import os

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


def get_api_key() -> str:
    return os.environ.get("MONITOR_API_KEY", "")


def _extract_key(request: Request) -> str | None:
    header = request.headers.get("X-API-Key")
    if header:
        return header
    return request.query_params.get("key")


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        api_key = get_api_key()
        if not api_key:
            return await call_next(request)

        path = request.url.path
        if path.startswith("/static/"):
            return await call_next(request)

        provided = _extract_key(request)
        if provided != api_key:
            return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)

        return await call_next(request)
