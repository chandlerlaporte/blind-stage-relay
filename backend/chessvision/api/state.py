"""Application state: builds and owns every service for one backend process."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field

from ..ai.analyst import ClaudeAnalyst
from ..analysis.review import ReviewService
from ..analysis.service import AnalysisService
from ..config import VERSION, AppConfig
from ..database import Database, Repositories
from ..engine import EngineManager, EngineUnavailable
from ..events import EventHub
from ..openings import OpeningBook
from ..safety.gate import SafetyGate
from ..safety.guardian import Guardian
from ..settings_service import SettingsService
from ..vision.service import VisionService
from ..watcher.live import LiveWatcher

log = logging.getLogger(__name__)


@dataclass
class AppState:
    config: AppConfig
    db: Database
    repos: Repositories
    settings: SettingsService
    hub: EventHub
    gate: SafetyGate
    guardian: Guardian
    engine: EngineManager
    book: OpeningBook
    analysis: AnalysisService
    review: ReviewService
    analyst: ClaudeAnalyst
    vision: VisionService
    watcher: LiveWatcher
    started_at: float = field(default_factory=time.time)
    sessions: dict[str, int] = field(default_factory=dict)
    shutdown_event: asyncio.Event | None = None
    _api_key: str | None = None
    _backup_task: asyncio.Task | None = None
    # Tests swap in an httpx.MockTransport; None means the real network.
    online_transport: object | None = None

    # ------------------------------------------------------------------ construction
    @classmethod
    def build(cls, config: AppConfig, *, client_factory=None, guardian_lister=None, grabber=None, context_probe=None) -> "AppState":
        config.ensure_dirs()
        db = Database(config.db_path)
        if not db.integrity_ok():
            log.error("Database integrity check failed; restoring is possible from %s", config.backup_dir)
        repos = Repositories(db)
        settings = SettingsService(repos)
        hub = EventHub()

        def on_safety_event(decision: str, reason: str, source: str, detail: str | None) -> None:
            repos.safety_events.log(decision, reason, source, detail)
            hub.publish("safety.event", {"decision": decision, "reason_code": reason, "source": source, "detail": detail})

        gate = SafetyGate(on_event=on_safety_event)
        exclude = {os.getpid()} | ({config.ui_pid} if config.ui_pid else set())
        guardian = Guardian(
            gate,
            extra_keywords=lambda: settings.get().safety_extra_blocked_keywords,
            exclude_pids=exclude,
            lister=guardian_lister,
        )
        s = settings.get()
        engine = EngineManager(
            config.resources_dir,
            s.stockfish_path or config.stockfish_path,
            threads=s.engine_threads,
            hash_mb=s.engine_hash_mb,
        )
        book = OpeningBook(repos)
        analysis = AnalysisService(engine, repos, settings, gate, book)
        review = ReviewService(analysis, repos)
        state_holder: dict = {}
        analyst = ClaudeAnalyst(repos, settings, key_provider=lambda: state_holder["s"].api_key, client_factory=client_factory)
        vision = VisionService(repos, settings, config.resources_dir)
        kwargs = {}
        if grabber is not None:
            kwargs["grabber"] = grabber
        watcher = LiveWatcher(vision, analysis, gate, settings, hub, context_probe=context_probe, exclude_pids=exclude, **kwargs)
        st = cls(config, db, repos, settings, hub, gate, guardian, engine, book, analysis, review, analyst, vision, watcher)
        st._api_key = config.anthropic_api_key
        state_holder["s"] = st
        return st

    # ------------------------------------------------------------------ credentials
    @property
    def api_key(self) -> str | None:
        return self._api_key

    def set_api_key(self, key: str | None) -> None:
        self._api_key = key.strip() if key and key.strip() else None

    # ------------------------------------------------------------------ lifecycle
    async def startup(self, start_engine: bool = True, start_guardian: bool = True) -> None:
        n = await asyncio.to_thread(self.book.ensure_loaded)
        log.info("Opening book: %d lines", n)
        try:
            age = self.db.last_backup_age_hours(self.config.backup_dir)
            if age is None or age > 24:
                await asyncio.to_thread(self.db.rotate_backup, self.config.backup_dir)
        except Exception:  # noqa: BLE001
            log.exception("database backup failed")
        if start_engine:
            try:
                await self.engine.start()
            except EngineUnavailable as exc:
                log.error("Stockfish unavailable: %s", exc)
        if start_guardian:
            self.guardian.start()
        self._backup_task = asyncio.create_task(self._periodic_backup(), name="db-backup")

    async def _periodic_backup(self) -> None:
        while True:
            await asyncio.sleep(6 * 3600)
            try:
                await asyncio.to_thread(self.db.rotate_backup, self.config.backup_dir)
            except Exception:  # noqa: BLE001
                log.exception("periodic backup failed")

    async def shutdown(self) -> None:
        log.info("Shutting down services")
        if self._backup_task:
            self._backup_task.cancel()
        await self.watcher.stop()
        for job in list(self.review.jobs.values()):
            if job.task and not job.task.done():
                job.task.cancel()
        await self.guardian.stop()
        await self.engine.stop()
        for sid in self.sessions.values():
            try:
                self.repos.sessions.end(sid)
            except Exception:  # noqa: BLE001
                pass
        self.db.close()

    # ------------------------------------------------------------------ helpers
    def record_session_position(self, source: str, epd: str, fen: str) -> None:
        try:
            if source not in self.sessions:
                self.sessions[source] = self.repos.sessions.start("live" if source == "screen" else "position", source)
            self.repos.sessions.add_position(self.sessions[source], epd, fen)
        except Exception:  # noqa: BLE001
            log.exception("could not record session position")

    def status(self) -> dict:
        return {
            "app": "ChessVision AI",
            "version": VERSION,
            "uptime_s": round(time.time() - self.started_at, 1),
            "engine": {
                "running": self.engine.status.running,
                "name": self.engine.status.name,
                "path": self.engine.status.path,
                "error": self.engine.status.error,
                "restarts": self.engine.status.restarts,
                "options": self.engine.status.options,
            },
            "ai": self.analyst.availability(),
            "safety": self.gate.status(self.guardian.status()),
            "watch": self.watcher.state.to_dict(),
            "vision": {"generic_templates": len(self.vision.generic.templates), "active_profile_id": self.settings.get().active_vision_profile_id},
            "database": {
                "path": str(self.config.db_path),
                "games": self.repos.games.count(),
                "positions": self.repos.positions.count(),
                "engine_evaluations": self.repos.evals.count(),
                "explanations": self.repos.explanations.count(),
                "openings": self.repos.openings.count(),
                "last_backup_age_h": self.db.last_backup_age_hours(self.config.backup_dir),
            },
            "cache": self.analysis.stats,
            "setup_complete": self.settings.get().setup_complete,
        }
