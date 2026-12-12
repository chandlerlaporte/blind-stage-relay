"""The fair-play safety gate.

Policy (fail-closed):

* Engine recommendations are only produced after :meth:`SafetyGate.check_analysis`
  allows them. Every analysis entry point in the backend calls it.
* Screen-captured positions need a *screen clearance* issued for that exact
  piece placement after the window context was classified as an analysis page
  or offline application. Unknown context means no clearance.
* When an active online game is detected (by the live watcher or by the
  background guardian), a global lockout disables recommendations for every
  source, including manual entry and PGN, until no live game has been seen for
  ``lockout_seconds``.
* Positions recognised from a blocked screen context are remembered for a while
  and refused even if they are re-entered manually.

The gate never plays moves, clicks, or interacts with other applications.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from .context import ContextVerdict

log = logging.getLogger(__name__)

ANALYSIS_SOURCES = {"manual", "pgn", "offline", "screen", "image", "demo", "review"}


@dataclass
class SafetyDecision:
    allowed: bool
    reason_code: str
    message: str
    source: str
    context: dict | None = None
    lockout_remaining_s: float = 0.0

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason_code": self.reason_code,
            "message": self.message,
            "source": self.source,
            "context": self.context,
            "lockout_remaining_s": round(self.lockout_remaining_s, 1),
        }


@dataclass
class _Clearance:
    placement: str
    issued_at: float
    verdict: dict


@dataclass
class SafetyGate:
    lockout_seconds: float = 120.0
    clearance_ttl: float = 600.0
    blocked_memory_seconds: float = 1800.0
    clock: Callable[[], float] = time.monotonic
    on_event: Callable[[str, str, str, str | None], None] | None = None
    _lock_until: float = 0.0
    _last_live: dict | None = None
    _clearances: "OrderedDict[str, _Clearance]" = field(default_factory=OrderedDict)
    _blocked: "OrderedDict[str, float]" = field(default_factory=OrderedDict)
    _mutex: threading.RLock = field(default_factory=threading.RLock)

    # ------------------------------------------------------------------ live detection
    def report_live_game(self, verdict: ContextVerdict, origin: str) -> None:
        with self._mutex:
            first = not self.locked
            self._lock_until = self.clock() + self.lockout_seconds
            self._last_live = {**verdict.to_dict(), "origin": origin}
            self._clearances.clear()  # all screen clearances are void while a game is live
        if first:
            log.warning("Active online game detected (%s): %s", origin, verdict.title)
            self._emit("blocked", "live_game_detected", origin, verdict.title)

    @property
    def locked(self) -> bool:
        return self.clock() < self._lock_until

    def lockout_remaining(self) -> float:
        return max(0.0, self._lock_until - self.clock())

    # ------------------------------------------------------------------ screen positions
    def evaluate_screen(self, placement: str, verdict: ContextVerdict) -> SafetyDecision:
        """Classify a recognised screen position; issue a clearance when allowed."""
        if verdict.kind == "active_game":
            self.report_live_game(verdict, "watcher")
        with self._mutex:
            if verdict.allowed and not self.locked:
                self._clearances[placement] = _Clearance(placement, self.clock(), verdict.to_dict())
                self._clearances.move_to_end(placement)
                while len(self._clearances) > 256:
                    self._clearances.popitem(last=False)
                return SafetyDecision(True, "screen_context_allowed", verdict.message, "screen", verdict.to_dict())
            self._blocked[placement] = self.clock()
            self._blocked.move_to_end(placement)
            while len(self._blocked) > 512:
                self._blocked.popitem(last=False)
        if self.locked:
            d = SafetyDecision(
                False,
                "live_game_lockout",
                "An online game in progress was detected. Engine recommendations are disabled until it ends.",
                "screen",
                verdict.to_dict(),
                self.lockout_remaining(),
            )
        else:
            d = SafetyDecision(False, verdict.reason_code, verdict.message, "screen", verdict.to_dict())
        self._emit("blocked", d.reason_code, "screen", verdict.title)
        return d

    # ------------------------------------------------------------------ analysis entry
    def check_analysis(self, source: str, placement: str) -> SafetyDecision:
        if source not in ANALYSIS_SOURCES:
            return SafetyDecision(False, "unknown_source", "Unknown position source.", source)
        with self._mutex:
            if self.locked:
                return SafetyDecision(
                    False,
                    "live_game_lockout",
                    "An online game in progress was detected. Engine recommendations are disabled for all "
                    "positions until no live game has been visible for two minutes.",
                    source,
                    self._last_live,
                    self.lockout_remaining(),
                )
            now = self.clock()
            for k, ts in list(self._blocked.items()):
                if now - ts > self.blocked_memory_seconds:
                    del self._blocked[k]
            if source == "screen":
                c = self._clearances.get(placement)
                if c is None or now - c.issued_at > self.clearance_ttl:
                    return SafetyDecision(
                        False,
                        "screen_context_unverified",
                        "This screen position has not been verified as coming from an analysis board or offline source.",
                        source,
                    )
                return SafetyDecision(True, "screen_context_allowed", "Verified analysis context.", source, c.verdict)
            if placement in self._blocked:
                return SafetyDecision(
                    False,
                    "matches_blocked_screen_position",
                    "This position was recently seen in a window where analysis is not allowed.",
                    source,
                )
        return SafetyDecision(True, "source_allowed", f"Analysis allowed for {source} positions.", source)

    def status(self, guardian: dict | None = None) -> dict:
        return {
            "locked": self.locked,
            "lockout_remaining_s": round(self.lockout_remaining(), 1),
            "last_live_game": self._last_live if self.locked else None,
            "guardian": guardian,
            "policy": "fail-closed",
        }

    def _emit(self, decision: str, reason: str, source: str, detail: str | None) -> None:
        if self.on_event:
            try:
                self.on_event(decision, reason, source, detail)
            except Exception:  # noqa: BLE001
                log.exception("safety event logging failed")
