"""Background scan of visible windows for online games in progress.

Runs independently of screen capture so that manual entry and PGN analysis are
also locked while a live game window is visible (Windows only). The scan reads
window titles and process names; it never reads page content.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Callable

from . import window_probe
from .context import WindowContext, is_live_game_window
from .gate import SafetyGate

log = logging.getLogger(__name__)


class Guardian:
    def __init__(
        self,
        gate: SafetyGate,
        extra_keywords: Callable[[], list[str]],
        exclude_pids: set[int] | None = None,
        interval_s: float = 2.0,
        lister: Callable[[], list[window_probe.WindowInfo]] | None = None,
    ):
        self.gate = gate
        self.extra_keywords = extra_keywords
        self.exclude_pids = set(exclude_pids or set()) | {os.getpid()}
        self.interval_s = interval_s
        self.lister = lister or window_probe.list_visible_windows
        self.available = lister is not None or window_probe.available()
        self._task: asyncio.Task | None = None
        self.last_scan: float | None = None
        self.windows_scanned = 0
        self.live_windows: list[str] = []

    def start(self) -> None:
        if self.available and self._task is None:
            self._task = asyncio.create_task(self._run(), name="safety-guardian")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def scan_once(self) -> list[str]:
        windows = await asyncio.to_thread(self.lister)
        extra = self.extra_keywords()
        live = []
        for w in windows:
            if w.pid in self.exclude_pids or w.title.startswith("ChessVision AI"):
                continue
            verdict = is_live_game_window(WindowContext(w.title, w.process_name, w.pid), extra)
            if verdict is not None:
                live.append(w.title)
                self.gate.report_live_game(verdict, "guardian")
        self.last_scan = time.time()
        self.windows_scanned = len(windows)
        self.live_windows = live
        return live

    async def _run(self) -> None:
        while True:
            try:
                await self.scan_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("guardian scan failed")
            await asyncio.sleep(self.interval_s)

    def status(self) -> dict:
        return {
            "available": self.available,
            "running": self._task is not None and not self._task.done(),
            "last_scan": self.last_scan,
            "windows_scanned": self.windows_scanned,
            "live_game_windows": len(self.live_windows),
        }
