"""Validated user preferences persisted in SQLite."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from .database import Repositories


class PresetConfig(BaseModel):
    depth: int = Field(ge=1, le=60)
    time_ms: int = Field(ge=50, le=120_000)


def _default_presets() -> dict[str, PresetConfig]:
    return {
        "quick": PresetConfig(depth=12, time_ms=400),
        "balanced": PresetConfig(depth=18, time_ms=2000),
        "deep": PresetConfig(depth=26, time_ms=8000),
    }


class UserSettings(BaseModel):
    # Engine
    preset: Literal["quick", "balanced", "deep"] = "balanced"
    presets: dict[str, PresetConfig] = Field(default_factory=_default_presets)
    multipv: int = Field(3, ge=1, le=5)
    engine_threads: int = Field(2, ge=1, le=64)
    engine_hash_mb: int = Field(128, ge=16, le=4096)
    stockfish_path: str | None = None
    detect_threats: bool = True
    review_depth: int = Field(14, ge=6, le=30)
    review_time_ms: int = Field(600, ge=100, le=10_000)
    # Claude
    claude_enabled: bool = True
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    claude_auto_explain: bool = False
    # Live capture
    capture_interval_ms: int = Field(1200, ge=250, le=10_000)
    capture_stable_frames: int = Field(2, ge=1, le=10)
    auto_analyze: bool = True
    analysis_debounce_ms: int = Field(600, ge=0, le=10_000)
    orientation_mode: Literal["auto", "white", "black"] = "auto"
    active_vision_profile_id: int | None = None
    confidence_threshold: float = Field(0.75, ge=0.3, le=0.99)
    # Safety (user may only tighten, never relax, the built-in policy)
    safety_extra_blocked_keywords: list[str] = Field(default_factory=list)
    # Stats
    player_names: list[str] = Field(default_factory=list)
    # Online accounts (public usernames only, used to fetch finished games)
    chesscom_username: str = Field("", max_length=30)
    lichess_username: str = Field("", max_length=30)
    auto_import_minutes: int = Field(0, ge=0, le=60)  # 0 = off
    auto_review_new_games: bool = True
    # Setup
    setup_complete: bool = False

    @field_validator("presets")
    @classmethod
    def _presets_complete(cls, v: dict[str, PresetConfig]) -> dict[str, PresetConfig]:
        merged = _default_presets()
        for k, cfg in v.items():
            if k not in merged:
                raise ValueError(f"unknown preset '{k}'")
            merged[k] = cfg
        return merged

    @field_validator("claude_model")
    @classmethod
    def _model_shape(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("claude-") or len(v) > 64:
            raise ValueError("model id must be a claude-* model id")
        return v

    @field_validator("chesscom_username", "lichess_username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = (v or "").strip()
        if v and not re.match(r"^[A-Za-z0-9_-]{2,30}$", v):
            raise ValueError("usernames are 2-30 letters, digits, '_' or '-'")
        return v

    @field_validator("safety_extra_blocked_keywords", "player_names")
    @classmethod
    def _clean_list(cls, v: list[str]) -> list[str]:
        return [s.strip()[:64] for s in v if s and s.strip()][:50]


class SettingsService:
    def __init__(self, repos: Repositories):
        self.repos = repos
        self._cache: UserSettings | None = None

    def get(self) -> UserSettings:
        if self._cache is None:
            stored = self.repos.settings.get_all()
            try:
                self._cache = UserSettings(**stored)
            except ValidationError:
                # Corrupt or outdated values: keep the valid keys, drop the rest.
                good: dict[str, Any] = {}
                for k, v in stored.items():
                    try:
                        UserSettings(**{k: v})
                        good[k] = v
                    except ValidationError:
                        continue
                self._cache = UserSettings(**good)
        return self._cache

    def update(self, patch: dict[str, Any]) -> UserSettings:
        current = self.get().model_dump()
        unknown = set(patch) - set(current)
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        current.update(patch)
        new = UserSettings(**current)  # raises ValidationError on bad input
        dumped = new.model_dump()
        self.repos.settings.set_many({k: dumped[k] for k in patch})
        self._cache = new
        return new
