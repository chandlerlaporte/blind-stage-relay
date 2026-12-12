"""Stockfish process management over UCI (python-chess async API).

One long-lived engine process is shared by the application. Requests are
serialised with a lock so concurrent callers never interleave UCI commands;
a crashed engine is restarted transparently on the next request.
"""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

import chess
import chess.engine

log = logging.getLogger(__name__)

ProgressCallback = Callable[[list[chess.engine.InfoDict], float], Awaitable[None]]


class EngineUnavailable(RuntimeError):
    pass


def candidate_binaries(resources_dir: Path, configured: str | None) -> list[str]:
    """Ordered list of Stockfish executables to try."""
    out: list[str] = []
    if configured:
        out.append(configured)
    env = os.environ.get("STOCKFISH_PATH")
    if env:
        out.append(env)
    bin_dir = resources_dir / "stockfish" / "bin"
    machine = platform.machine().lower()
    if sys.platform == "win32":
        names = ["stockfish-windows-x86-64-avx2.exe", "stockfish-windows-x86-64-sse41-popcnt.exe", "stockfish-windows-x86-64.exe", "stockfish.exe"]
    elif sys.platform == "darwin":
        names = ["stockfish-macos-m1-apple-silicon" if "arm" in machine else "stockfish-macos-x86-64-avx2", "stockfish"]
    else:
        names = ["stockfish-linux-x86-64-avx2", "stockfish-linux-x86-64-sse41-popcnt", "stockfish-linux-x86-64", "stockfish"]
    out.extend(str(bin_dir / n) for n in names)
    which = shutil.which("stockfish")
    if which:
        out.append(which)
    for extra in ("/usr/games/stockfish", "/usr/local/bin/stockfish"):
        out.append(extra)
    seen: set[str] = set()
    uniq = []
    for c in out:
        if c not in seen and Path(c).is_file():
            seen.add(c)
            uniq.append(c)
    return uniq


@dataclass
class EngineStatus:
    running: bool = False
    path: str | None = None
    name: str | None = None
    error: str | None = None
    restarts: int = 0
    options: dict = field(default_factory=dict)


class EngineManager:
    def __init__(self, resources_dir: Path, configured_path: str | None = None, threads: int = 2, hash_mb: int = 128):
        self.resources_dir = resources_dir
        self.configured_path = configured_path
        self.threads = threads
        self.hash_mb = hash_mb
        self._engine: chess.engine.UciProtocol | None = None
        self._transport: asyncio.SubprocessTransport | None = None
        self._lock = asyncio.Lock()
        self._start_lock = asyncio.Lock()
        self.status = EngineStatus()

    @property
    def name(self) -> str:
        return self.status.name or "unknown"

    async def start(self) -> None:
        async with self._start_lock:
            if self._engine is not None:
                return
            candidates = candidate_binaries(self.resources_dir, self.configured_path)
            if not candidates:
                self.status = EngineStatus(error="Stockfish was not found. Install it or set its path in Settings.")
                raise EngineUnavailable(self.status.error)
            last_error = None
            for path in candidates:
                try:
                    transport, engine = await asyncio.wait_for(chess.engine.popen_uci(path), timeout=15)
                    options = {}
                    if "Threads" in engine.options:
                        options["Threads"] = max(1, min(self.threads, os.cpu_count() or 1))
                    if "Hash" in engine.options:
                        options["Hash"] = self.hash_mb
                    if options:
                        await engine.configure(options)
                    # Smoke test: a trivial search must succeed (catches illegal-instruction builds).
                    await asyncio.wait_for(engine.analyse(chess.Board(), chess.engine.Limit(depth=1)), timeout=10)
                    self._engine, self._transport = engine, transport
                    restarts = self.status.restarts
                    self.status = EngineStatus(
                        running=True, path=path, name=engine.id.get("name", Path(path).name), restarts=restarts, options=options
                    )
                    log.info("Engine started: %s (%s)", self.status.name, path)
                    return
                except Exception as exc:  # noqa: BLE001 - try the next candidate
                    last_error = f"{Path(path).name}: {exc!r}"
                    log.warning("Engine candidate failed: %s", last_error)
            self.status = EngineStatus(error=f"Could not start Stockfish ({last_error}).")
            raise EngineUnavailable(self.status.error)

    async def reconfigure(self, *, path: str | None, threads: int, hash_mb: int) -> None:
        changed_path = path != self.configured_path
        self.configured_path, self.threads, self.hash_mb = path, threads, hash_mb
        if changed_path:
            await self.stop()
            await self.start()
        elif self._engine is not None:
            async with self._lock:
                opts = {}
                if "Threads" in self._engine.options:
                    opts["Threads"] = max(1, min(threads, os.cpu_count() or 1))
                if "Hash" in self._engine.options:
                    opts["Hash"] = hash_mb
                await self._engine.configure(opts)
                self.status.options = opts

    async def stop(self, timeout: float = 3.0) -> None:
        engine = self._engine
        self._engine = None
        self.status.running = False
        if engine is None:
            return
        try:
            await asyncio.wait_for(engine.quit(), timeout=timeout)
        except Exception:  # noqa: BLE001
            log.warning("Engine did not quit gracefully; killing it")
            if self._transport is not None:
                try:
                    self._transport.kill()
                except Exception:  # noqa: BLE001
                    pass
        self._transport = None

    async def _ensure(self) -> chess.engine.UciProtocol:
        if self._engine is None:
            await self.start()
        assert self._engine is not None
        return self._engine

    async def _restart(self) -> None:
        self.status.restarts += 1
        await self.stop(timeout=1.0)
        await self.start()

    async def analyse(
        self,
        board: chess.Board,
        *,
        depth: int | None,
        time_ms: int | None,
        multipv: int,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[list[chess.engine.InfoDict], float]:
        """Run a search; returns (infos per PV, elapsed seconds)."""
        limit = chess.engine.Limit(depth=depth, time=(time_ms / 1000.0) if time_ms else None)
        multipv = max(1, min(multipv, board.legal_moves.count() or 1))
        for attempt in (1, 2):
            async with self._lock:
                engine = await self._ensure()
                t0 = time.perf_counter()
                try:
                    if on_progress is None:
                        infos = await engine.analyse(board, limit, multipv=multipv)
                    else:
                        infos = await self._stream(engine, board, limit, multipv, on_progress, t0)
                    return list(infos), time.perf_counter() - t0
                except chess.engine.EngineTerminatedError:
                    log.error("Engine terminated during analysis (attempt %d)", attempt)
                    self._engine = None
                    self.status.running = False
            if attempt == 1:
                async with self._lock:
                    await self._restart()
        raise EngineUnavailable("Stockfish crashed twice while analysing this position.")

    async def _stream(self, engine, board, limit, multipv, on_progress, t0):
        last_emit = 0.0
        last_depth = 0
        with await engine.analysis(board, limit, multipv=multipv) as analysis:
            async for info in analysis:
                depth = info.get("depth", 0)
                now = time.perf_counter()
                if depth > last_depth and info.get("multipv", 1) == multipv and "pv" in info and now - last_emit > 0.25:
                    last_depth = depth
                    last_emit = now
                    snapshot = [dict(i) for i in analysis.multipv]
                    try:
                        await on_progress(snapshot, now - t0)
                    except Exception:  # noqa: BLE001 - never let a UI callback kill the search
                        log.exception("progress callback failed")
            return analysis.multipv
