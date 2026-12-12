"""Live screen watcher.

Loop: capture the user-selected region -> wait until the picture settles ->
recognise the board -> classify the window under the region -> ask the safety
gate -> optionally run (debounced) engine analysis.

Recognition continues while recommendations are blocked, so the user can still
see what was read; engine output is only produced when the gate allows it. The
watcher only *reads* pixels: it never clicks, types or talks to other programs.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

import chess

from ..analysis.service import AnalysisBlocked, AnalysisService
from ..events import EventHub
from ..safety import window_probe
from ..safety.context import ContextVerdict, WindowContext, classify_window
from ..safety.gate import SafetyGate
from ..settings_service import SettingsService
from ..vision import capture
from ..vision.change import FrameChangeDetector
from ..vision.service import VisionService

log = logging.getLogger(__name__)

CONTEXT_RECHECK_S = 2.0


def infer_move(prev_fen: str | None, placement: str) -> tuple[chess.Board, chess.Move, str] | None:
    """If ``placement`` is reachable from ``prev_fen`` by one legal move, return the new board.

    Tries both sides to move for the previous position, because the side to move
    of a screen position is often unknown. Returns (board_after, move, san).
    """
    if not prev_fen:
        return None
    try:
        base = chess.Board(prev_fen)
    except ValueError:
        return None
    for turn in (base.turn, not base.turn):
        b = base.copy(stack=False)
        b.turn = turn
        b.ep_square = base.ep_square if turn == base.turn else None
        if not b.is_valid() and turn != base.turn:
            continue
        for mv in b.legal_moves:
            b.push(mv)
            if b.board_fen() == placement:
                b.pop()
                san = b.san(mv)
                b.push(mv)
                return b, mv, san
            b.pop()
    return None


@dataclass
class WatchState:
    running: bool = False
    region: dict | None = None
    started_at: float | None = None
    frames: int = 0
    recognitions: int = 0
    last_status: str | None = None
    last_fen: str | None = None
    last_confidence: float | None = None
    last_context: dict | None = None
    last_decision: dict | None = None
    last_error: str | None = None
    history_uci: list[str] = field(default_factory=list)
    history_san: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "running": self.running,
            "region": self.region,
            "started_at": self.started_at,
            "frames": self.frames,
            "recognitions": self.recognitions,
            "last_status": self.last_status,
            "last_fen": self.last_fen,
            "last_confidence": self.last_confidence,
            "last_context": self.last_context,
            "last_decision": self.last_decision,
            "last_error": self.last_error,
            "moves_seen": len(self.history_uci),
        }


def strip_recognition(res: dict) -> dict:
    """Recognition payload for events: per-square probability tables are dropped."""
    out = {k: v for k, v in res.items() if k != "squares"}
    if "squares" in res:
        out["squares"] = {k: {"piece": v.get("piece"), "confidence": v.get("confidence")} for k, v in res["squares"].items()}
    return out


class LiveWatcher:
    def __init__(
        self,
        vision: VisionService,
        analysis: AnalysisService,
        gate: SafetyGate,
        settings: SettingsService,
        hub: EventHub,
        grabber: Callable[[dict], object] = capture.grab,
        context_probe: Callable[[dict], WindowContext | None] | None = None,
        exclude_pids: set[int] | None = None,
    ):
        self.vision = vision
        self.analysis = analysis
        self.gate = gate
        self.settings = settings
        self.hub = hub
        self.grabber = grabber
        self.exclude_pids = set(exclude_pids or set())
        self.context_probe = context_probe or self._probe_window
        self.state = WatchState()
        self._task: asyncio.Task | None = None
        self._analysis_task: asyncio.Task | None = None
        self._last_analyzed: str | None = None
        self._ctx_checked = 0.0
        self._verdict: ContextVerdict | None = None
        self._view_key: tuple | None = None

    # ------------------------------------------------------------------ context
    def _probe_window(self, region: dict) -> WindowContext | None:
        cx = int(region["left"] + region["width"] / 2)
        cy = int(region["top"] + region["height"] / 2)
        w = window_probe.window_at_point(cx, cy, self.exclude_pids)
        if w is None:
            return None
        return WindowContext(w.title, w.process_name, w.pid)

    async def _context(self, force: bool = False) -> ContextVerdict:
        now = time.monotonic()
        if force or self._verdict is None or now - self._ctx_checked > CONTEXT_RECHECK_S:
            ctx = await asyncio.to_thread(self.context_probe, self.state.region or {})
            self._verdict = classify_window(ctx, self.settings.get().safety_extra_blocked_keywords)
            self._ctx_checked = now
            if self._verdict.kind == "active_game":
                self.gate.report_live_game(self._verdict, "watcher")
        return self._verdict

    def _board_view(self, img):
        """Crop to the last known board so changes elsewhere (clocks, chat) are ignored."""
        loc = self.vision.last_location
        if loc is None:
            return img, None
        h, w = img.shape[:2]
        m = int(loc.size * 0.03)
        x0, y0 = max(0, int(loc.x) - m), max(0, int(loc.y) - m)
        x1, y1 = min(w, int(loc.x + loc.size) + m), min(h, int(loc.y + loc.size) + m)
        if x1 - x0 < 32 or y1 - y0 < 32:
            return img, None
        return img[y0:y1, x0:x1], (x0, y0, x1, y1)

    # ------------------------------------------------------------------ lifecycle
    def start(self, region: dict) -> dict:
        for k in ("left", "top", "width", "height"):
            if k not in region:
                raise ValueError(f"region.{k} is required")
        if int(region["width"]) < 64 or int(region["height"]) < 64:
            raise ValueError("Capture region must be at least 64x64 pixels.")
        if self._task and not self._task.done():
            self._task.cancel()
        self.state = WatchState(running=True, region={k: int(region[k]) for k in ("left", "top", "width", "height")}, started_at=time.time())
        self.vision.last_location = None
        self._last_analyzed = None
        self._verdict = None
        self._view_key = None
        self._task = asyncio.create_task(self._run(), name="live-watcher")
        self.hub.publish("watch.started", self.state.to_dict())
        return self.state.to_dict()

    async def stop(self) -> dict:
        for t in (self._task, self._analysis_task):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        self._task = None
        self._analysis_task = None
        was_running = self.state.running
        self.state.running = False
        if was_running:
            self.hub.publish("watch.stopped", self.state.to_dict())
        return self.state.to_dict()

    # ------------------------------------------------------------------ loop
    async def _run(self) -> None:
        s = self.settings.get()
        detector = FrameChangeDetector(stable_frames=s.capture_stable_frames)
        errors = 0
        while True:
            t0 = time.monotonic()
            s = self.settings.get()
            detector.stable_frames = s.capture_stable_frames
            try:
                img = await asyncio.to_thread(self.grabber, self.state.region)
                self.state.frames += 1
                view, key = self._board_view(img)
                if key != self._view_key:
                    detector.reset()
                    self._view_key = key
                frame_state = detector.update(view)
                verdict = await self._context()
                if frame_state == "settled":
                    await self._on_settled(img, verdict)
                elif self.state.last_decision and self.state.last_decision.get("allowed") and not verdict.allowed:
                    # The window changed (e.g. analysis page -> live game) while the board did not.
                    await self._revoke(verdict)
                errors = 0
                self.state.last_error = None
            except asyncio.CancelledError:
                raise
            except capture.CaptureError as exc:
                errors += 1
                self.state.last_error = str(exc)
                self.hub.publish("watch.error", {"message": str(exc)})
                if errors >= 5:
                    log.warning("Stopping watcher after repeated capture errors: %s", exc)
                    self.state.running = False
                    self.hub.publish("watch.stopped", {**self.state.to_dict(), "reason": "capture_error"})
                    return
            except Exception as exc:  # noqa: BLE001
                errors += 1
                log.exception("watcher iteration failed")
                self.state.last_error = f"{type(exc).__name__}: {exc}"
                if errors >= 10:
                    self.state.running = False
                    self.hub.publish("watch.stopped", {**self.state.to_dict(), "reason": "error"})
                    return
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.05, s.capture_interval_ms / 1000 - elapsed))

    async def _revoke(self, verdict: ContextVerdict) -> None:
        placement = (self.state.last_fen or "").split(" ")[0]
        decision = self.gate.evaluate_screen(placement, verdict).to_dict()
        self.state.last_decision = decision
        self.state.last_context = verdict.to_dict()
        if self._analysis_task and not self._analysis_task.done():
            self._analysis_task.cancel()
        self._last_analyzed = None
        self.hub.publish("watch.safety", {"decision": decision, "context": verdict.to_dict()})

    async def _on_settled(self, img, verdict: ContextVerdict) -> None:
        prev_fen = self.state.last_fen
        res = await self.vision.recognize(img, use_hint=True)
        self.state.recognitions += 1
        self.state.last_status = res.get("status")
        if res.get("status") not in ("ok", "invalid"):
            self.vision.last_location = None  # search the full region next time
            self.hub.publish("watch.position", {"recognition": res, "context": verdict.to_dict(), "decision": None})
            return

        placement = res["board_fen"]
        if prev_fen and placement == prev_fen.split(" ")[0]:
            return  # same position (e.g. hover effects settled)

        # Side to move: a legal move from the previous position is the most reliable signal.
        moved = infer_move(prev_fen, placement)
        if moved is not None:
            board, mv, san = moved
            res["fen"] = board.fen()
            res["side_to_move"] = "white" if board.turn else "black"
            res["turn_source"] = "move_sequence"
            res["last_move"] = {"uci": mv.uci(), "san": san}
            self.state.history_uci.append(mv.uci())
            self.state.history_san.append(san)
        else:
            self.state.history_uci, self.state.history_san = [], []

        verdict = await self._context(force=True)
        decision = self.gate.evaluate_screen(placement, verdict).to_dict()
        self.state.last_fen = res["fen"]
        self.state.last_confidence = res.get("confidence")
        self.state.last_context = verdict.to_dict()
        self.state.last_decision = decision
        self.hub.publish(
            "watch.position",
            {"recognition": strip_recognition(res), "context": verdict.to_dict(), "decision": decision, "history_san": self.state.history_san[-40:]},
        )

        s = self.settings.get()
        if (
            decision["allowed"]
            and s.auto_analyze
            and res["status"] == "ok"
            and not res.get("needs_confirmation")
            and res["fen"] != self._last_analyzed
        ):
            if self._analysis_task and not self._analysis_task.done():
                self._analysis_task.cancel()
            self._analysis_task = asyncio.create_task(self._debounced_analysis(res["fen"], s.analysis_debounce_ms / 1000))

    async def _debounced_analysis(self, fen: str, delay: float) -> None:
        await asyncio.sleep(delay)
        if fen != self.state.last_fen:
            return
        self._last_analyzed = fen

        async def progress(p: dict) -> None:
            self.hub.publish("analysis.progress", {"fen": fen, "origin": "watch", **p})

        try:
            result = await self.analysis.analyze(fen, source="screen", history_uci=list(self.state.history_uci), on_progress=progress)
            self.hub.publish("analysis.result", {"origin": "watch", "result": result, "history_san": self.state.history_san[-40:]})
        except AnalysisBlocked as exc:
            self.hub.publish("analysis.blocked", {"origin": "watch", "fen": fen, "decision": exc.decision})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("watch analysis failed")
            self.hub.publish("analysis.error", {"origin": "watch", "fen": fen, "message": str(exc)})
