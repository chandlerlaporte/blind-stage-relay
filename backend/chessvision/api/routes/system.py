"""Health, status, settings, safety, engine and credential endpoints."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from ...config import VERSION
from ...engine import EngineUnavailable
from ..deps import State, require_admin
from ..models import CredentialBody
from ..state import AppState

log = logging.getLogger(__name__)
router = APIRouter()
public = APIRouter()
internal = APIRouter(prefix="/internal", dependencies=[Depends(require_admin)])

ENGINE_KEYS = {"engine_threads", "engine_hash_mb", "stockfish_path"}


@public.get("/health")
def health() -> dict:
    return {"ok": True, "app": "ChessVision AI", "version": VERSION}


@router.get("/status")
def status(st: AppState = State) -> dict:
    return st.status()


@router.get("/settings")
def get_settings(st: AppState = State) -> dict:
    return st.settings.get().model_dump()


@router.patch("/settings")
async def patch_settings(patch: dict, st: AppState = State) -> dict:
    if len(patch) > 40:
        raise HTTPException(422, {"error": "invalid_settings", "message": "Too many keys."})
    try:
        new = st.settings.update(patch)
    except ValidationError as exc:
        raise HTTPException(422, {"error": "invalid_settings", "message": "; ".join(e["msg"] for e in exc.errors()[:5])})
    except ValueError as exc:
        raise HTTPException(422, {"error": "invalid_settings", "message": str(exc)})
    if ENGINE_KEYS & set(patch):
        try:
            await st.engine.reconfigure(path=new.stockfish_path or st.config.stockfish_path, threads=new.engine_threads, hash_mb=new.engine_hash_mb)
        except EngineUnavailable as exc:
            log.warning("engine reconfigure failed: %s", exc)
    return new.model_dump()


@router.get("/engine")
def engine_status(st: AppState = State) -> dict:
    return st.status()["engine"]


@router.post("/engine/restart")
async def engine_restart(st: AppState = State) -> dict:
    await st.engine.stop()
    try:
        await st.engine.start()
    except EngineUnavailable as exc:
        raise HTTPException(503, {"error": "engine_unavailable", "message": str(exc)})
    return st.status()["engine"]


@router.get("/safety")
def safety(st: AppState = State) -> dict:
    return st.gate.status(st.guardian.status())


@router.get("/safety/events")
def safety_events(limit: int = 50, st: AppState = State) -> dict:
    return {"events": st.repos.safety_events.recent(max(1, min(limit, 500)))}


@router.post("/ai/test")
async def ai_test(st: AppState = State) -> dict:
    avail = st.analyst.availability()
    if not avail["available"]:
        return {"ok": False, "code": avail["reason"], "message": avail["message"]}
    return await st.analyst.test_connection()


@router.get("/ai")
def ai_status(st: AppState = State) -> dict:
    return st.analyst.availability()


@router.post("/system/backup")
async def backup(st: AppState = State) -> dict:
    path = await asyncio.to_thread(st.db.rotate_backup, st.config.backup_dir)
    return {"backup": str(path) if path else None}


# ---------------------------------------------------------------------- internal (Electron main process only)
@internal.post("/credentials")
def set_credentials(body: CredentialBody, st: AppState = State) -> dict:
    st.set_api_key(body.anthropic_api_key)
    return {"anthropic_api_key_set": st.api_key is not None}


@internal.post("/shutdown")
async def shutdown(st: AppState = State) -> dict:
    if st.shutdown_event is not None:
        st.shutdown_event.set()
    return {"shutting_down": True}
