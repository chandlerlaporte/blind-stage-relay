"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..chesscore.position import PositionError
from ..config import VERSION
from ..engine import EngineUnavailable
from .deps import require_token
from .routes import games, position, system, vision
from .state import AppState

log = logging.getLogger(__name__)

DEFAULT_ORIGINS = ("app://chessvision", "http://localhost:5173", "http://127.0.0.1:5173")


def create_app(state: AppState, *, run_lifecycle: bool = True, allowed_hosts: list[str] | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if run_lifecycle:
            await state.startup()
        yield
        if run_lifecycle:
            await state.shutdown()

    app = FastAPI(title="ChessVision AI backend", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cv = state

    # Only loopback host names: blocks DNS-rebinding attacks from web pages.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts or ["127.0.0.1", "localhost"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(DEFAULT_ORIGINS) + list(state.config.allowed_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-ChessVision-Token"],
        allow_credentials=False,
    )

    @app.exception_handler(PositionError)
    async def _position_error(_req: Request, exc: PositionError):
        return JSONResponse(status_code=422, content={"detail": {"error": "invalid_position", "code": exc.code, "message": exc.message, "errors": exc.errors}})

    @app.exception_handler(EngineUnavailable)
    async def _engine_error(_req: Request, exc: EngineUnavailable):
        return JSONResponse(status_code=503, content={"detail": {"error": "engine_unavailable", "message": str(exc)}})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError):
        errs = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg")} for e in exc.errors()[:10]]
        return JSONResponse(status_code=422, content={"detail": {"error": "invalid_request", "message": "Invalid request.", "errors": errs}})

    @app.exception_handler(Exception)
    async def _unhandled(_req: Request, exc: Exception):
        log.exception("Unhandled error: %s", exc)
        return JSONResponse(status_code=500, content={"detail": {"error": "internal_error", "message": "Internal error; see the backend log."}})

    auth = [Depends(require_token)]
    app.include_router(system.public, prefix="/api")
    app.include_router(system.internal, prefix="/api")
    for r in (system.router, position.router, games.router, vision.router):
        app.include_router(r, prefix="/api", dependencies=auth)

    @app.websocket("/api/ws")
    async def ws(websocket: WebSocket):
        token = websocket.query_params.get("token", "")
        if not token or not secrets.compare_digest(token, state.config.api_token):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        q = state.hub.subscribe()
        try:
            await websocket.send_json({"type": "hello", "data": {"version": VERSION, "status": state.status()}})
            while True:
                getter = asyncio.create_task(q.get())
                receiver = asyncio.create_task(websocket.receive_text())
                done, pending = await asyncio.wait({getter, receiver}, timeout=20, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                if not done:
                    await websocket.send_json({"type": "ping", "data": {}})
                    continue
                if receiver in done:
                    receiver.result()  # raises WebSocketDisconnect when closed; client messages are ignored
                if getter in done:
                    await websocket.send_json(getter.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            state.hub.unsubscribe(q)

    return app


__all__ = ["create_app", "HTTPException"]
