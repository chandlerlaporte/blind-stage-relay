"""Board recognition endpoints: image upload, one-shot capture, calibration, live watch."""

from __future__ import annotations

import asyncio
import base64
from typing import Literal

from fastapi import APIRouter, HTTPException

from ...safety.context import classify_window
from ...vision import capture
from ...vision.service import VisionError, decode_data_url, encode_png
from ...vision.synthetic import THEMES, render_board
from ...watcher.live import strip_recognition
from ..deps import State
from ..models import CalibrateBody, ImageBody, RegionBody
from ..state import AppState

router = APIRouter(prefix="/vision")


def _vision_error(exc: Exception) -> HTTPException:
    return HTTPException(422, {"error": "vision_error", "message": str(exc)})


async def _grab(st: AppState, region: dict):
    try:
        return await asyncio.to_thread(st.watcher.grabber, region)
    except capture.CaptureError as exc:
        raise HTTPException(503, {"error": "capture_unavailable", "message": str(exc)})


@router.get("/monitors")
def monitors() -> dict:
    return {"monitors": capture.monitors()}


@router.post("/recognize-image")
async def recognize_image(body: ImageBody, st: AppState = State) -> dict:
    """Recognise an uploaded screenshot. Analysis of the result uses source 'image'."""
    try:
        img = decode_data_url(body.image)
    except VisionError as exc:
        raise _vision_error(exc)
    res = await st.vision.recognize(img)
    return {"recognition": strip_recognition(res), "source": "image"}


@router.post("/capture")
async def capture_once(body: RegionBody, st: AppState = State) -> dict:
    """Capture the region once, recognise it and classify the window it belongs to."""
    region = body.region.model_dump()
    img = await _grab(st, region)
    res = await st.vision.recognize(img)
    ctx = await asyncio.to_thread(st.watcher.context_probe, region)
    verdict = classify_window(ctx, st.settings.get().safety_extra_blocked_keywords)
    decision = None
    if res.get("status") in ("ok", "invalid"):
        decision = st.gate.evaluate_screen(res["board_fen"], verdict).to_dict()
    elif verdict.kind == "active_game":
        st.gate.report_live_game(verdict, "capture")
    return {"recognition": strip_recognition(res), "context": verdict.to_dict(), "decision": decision, "source": "screen"}


@router.post("/calibrate")
async def calibrate(body: CalibrateBody, st: AppState = State) -> dict:
    if body.image:
        try:
            img = decode_data_url(body.image)
        except VisionError as exc:
            raise _vision_error(exc)
    elif body.region:
        img = await _grab(st, body.region.model_dump())
    else:
        raise HTTPException(422, {"error": "missing_input", "message": "Provide a capture region or an image."})
    try:
        return await st.vision.calibrate(img, body.name, body.orientation)
    except ValueError as exc:
        raise _vision_error(exc)


@router.get("/profiles")
def profiles(st: AppState = State) -> dict:
    return {"profiles": st.repos.vision_profiles.list(), "active_profile_id": st.settings.get().active_vision_profile_id}


@router.post("/profiles/{profile_id}/activate")
def activate(profile_id: int, st: AppState = State) -> dict:
    if st.repos.vision_profiles.get(profile_id) is None:
        raise HTTPException(404, {"error": "not_found", "message": "Profile not found."})
    st.settings.update({"active_vision_profile_id": profile_id})
    return {"active_profile_id": profile_id}


@router.post("/profiles/deactivate")
def deactivate(st: AppState = State) -> dict:
    st.settings.update({"active_vision_profile_id": None})
    return {"active_profile_id": None}


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: int, st: AppState = State) -> dict:
    if st.settings.get().active_vision_profile_id == profile_id:
        st.settings.update({"active_vision_profile_id": None})
    if not st.repos.vision_profiles.delete(profile_id):
        raise HTTPException(404, {"error": "not_found", "message": "Profile not found."})
    return {"deleted": profile_id}


@router.post("/watch/start")
async def watch_start(body: RegionBody, st: AppState = State) -> dict:
    try:
        return st.watcher.start(body.region.model_dump())
    except ValueError as exc:
        raise HTTPException(422, {"error": "invalid_region", "message": str(exc)})


@router.post("/watch/stop")
async def watch_stop(st: AppState = State) -> dict:
    return await st.watcher.stop()


@router.get("/watch")
def watch_status(st: AppState = State) -> dict:
    return st.watcher.state.to_dict()


@router.get("/sample-board")
def sample_board(
    fen: str = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    theme: Literal["green", "brown", "blue", "gray", "purple", "wood"] = "green",
    flipped: bool = False,
) -> dict:
    """A rendered test board for the setup wizard's recognition test (no screen access needed)."""
    if theme not in THEMES or len(fen) > 120:
        raise HTTPException(422, {"error": "invalid_input", "message": "Unknown theme or FEN too long."})
    try:
        img = render_board(fen, 400, theme, flipped=flipped)
    except ValueError as exc:
        raise HTTPException(422, {"error": "invalid_input", "message": str(exc)})
    return {"image": "data:image/png;base64," + base64.b64encode(encode_png(img)).decode(), "fen": fen}
