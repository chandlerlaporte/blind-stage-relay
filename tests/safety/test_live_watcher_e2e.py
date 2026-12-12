"""End-to-end: synthetic screen frames -> watcher -> recognition -> safety gate -> engine."""

import asyncio

import chess
import pytest
from conftest import requires_engine

from chessvision.api.state import AppState
from chessvision.safety.context import WindowContext
from chessvision.vision.synthetic import embed_in_screenshot, render_board

pytestmark = [requires_engine, pytest.mark.slow]

START = chess.STARTING_FEN
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"


def frame(fen):
    return embed_in_screenshot(render_board(fen, 440, "green", coords=True), canvas=(900, 640), offset=(120, 90))


class Screen:
    def __init__(self, title):
        self.frames = {"start": frame(START), "e4": frame(AFTER_E4)}
        self.current = "start"
        self.title = title

    def grab(self, region):
        return self.frames[self.current]

    def probe(self, region):
        return WindowContext(self.title, "chrome.exe")


async def make_state(config, screen):
    st = AppState.build(config, grabber=screen.grab, context_probe=screen.probe)
    st.settings.update({"capture_interval_ms": 250, "capture_stable_frames": 1, "analysis_debounce_ms": 0, "preset": "quick", "detect_threats": False})
    await st.startup(start_guardian=False)
    return st


async def collect(q, until, timeout=20.0):
    seen = []
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        try:
            msg = await asyncio.wait_for(q.get(), 0.5)
        except asyncio.TimeoutError:
            continue
        seen.append(msg)
        if until(seen):
            break
    return seen


REGION = {"left": 0, "top": 0, "width": 900, "height": 640}


async def test_analysis_page_allows_recommendations_and_tracks_moves(config):
    screen = Screen("Analysis Board - Chess.com - Google Chrome")
    st = await make_state(config, screen)
    q = st.hub.subscribe()
    try:
        st.watcher.start(REGION)
        seen = await collect(q, lambda s: any(m["type"] == "analysis.result" for m in s))
        pos = [m for m in seen if m["type"] == "watch.position"][0]["data"]
        assert pos["recognition"]["board_fen"] == chess.STARTING_BOARD_FEN
        assert pos["decision"]["allowed"] and pos["context"]["kind"] == "analysis"
        res = [m for m in seen if m["type"] == "analysis.result"][0]["data"]["result"]
        assert res["source"] == "screen" and res["engine"]["candidates"]

        screen.current = "e4"
        seen = await collect(q, lambda s: any(m["type"] == "analysis.result" for m in s))
        pos = [m for m in seen if m["type"] == "watch.position"][0]["data"]
        rec = pos["recognition"]
        assert rec["turn_source"] == "move_sequence" and rec["side_to_move"] == "black"
        assert rec["last_move"]["san"] == "e4" and pos["history_san"] == ["e4"]
        res = [m for m in seen if m["type"] == "analysis.result"][0]["data"]["result"]
        assert res["fen"].split()[1] == "b"
        assert res["opening"] is not None  # history passed through to opening detection
    finally:
        await st.shutdown()


async def test_live_game_blocks_recommendations_but_recognition_continues(config):
    screen = Screen("Live Chess - Chess.com - Google Chrome")
    st = await make_state(config, screen)
    q = st.hub.subscribe()
    try:
        st.watcher.start(REGION)
        seen = await collect(q, lambda s: any(m["type"] == "watch.position" for m in s))
        await asyncio.sleep(1.0)
        while not q.empty():
            seen.append(q.get_nowait())
        pos = [m for m in seen if m["type"] == "watch.position"][0]["data"]
        assert pos["recognition"]["board_fen"] == chess.STARTING_BOARD_FEN  # still recognised
        assert not pos["decision"]["allowed"] and pos["decision"]["reason_code"] == "live_game_lockout"
        assert not any(m["type"] == "analysis.result" for m in seen)
        assert st.gate.locked
        # Manual entry of the same position is refused during the lockout too.
        from chessvision.analysis.service import AnalysisBlocked

        with pytest.raises(AnalysisBlocked):
            await st.analysis.analyze(START, source="manual")
    finally:
        await st.shutdown()


async def test_unknown_window_fails_closed(config):
    screen = Screen("Some page - Google Chrome")
    st = await make_state(config, screen)
    q = st.hub.subscribe()
    try:
        st.watcher.start(REGION)
        seen = await collect(q, lambda s: any(m["type"] == "watch.position" for m in s))
        await asyncio.sleep(0.8)
        while not q.empty():
            seen.append(q.get_nowait())
        pos = [m for m in seen if m["type"] == "watch.position"][0]["data"]
        assert not pos["decision"]["allowed"] and pos["context"]["kind"] == "unknown"
        assert not any(m["type"] == "analysis.result" for m in seen)
        assert not st.gate.locked  # not a lockout, just no clearance
    finally:
        await st.shutdown()


async def test_context_change_revokes_permission(config):
    screen = Screen("Analysis Board - Chess.com - Google Chrome")
    st = await make_state(config, screen)
    q = st.hub.subscribe()
    try:
        st.watcher.start(REGION)
        await collect(q, lambda s: any(m["type"] == "analysis.result" for m in s))
        screen.title = "Live Chess - Chess.com - Google Chrome"
        seen = await collect(q, lambda s: any(m["type"] == "watch.safety" for m in s), timeout=8)
        ev = [m for m in seen if m["type"] == "watch.safety"][0]["data"]
        assert not ev["decision"]["allowed"]
        assert st.gate.locked
    finally:
        await st.shutdown()
