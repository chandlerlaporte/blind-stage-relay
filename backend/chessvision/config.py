"""Process-level configuration, resolved from environment variables.

User-editable preferences (presets, intervals, overlay options) live in the
SQLite ``user_settings`` table and are handled by
:mod:`chessvision.settings_service`. This module only holds values that are
fixed for the lifetime of the backend process.
"""

from __future__ import annotations

import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "ChessVision AI"
APP_SLUG = "ChessVisionAI"
VERSION = "1.0.0"

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


def _default_data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_SLUG
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_SLUG
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "chessvision-ai"


def _default_resources_dir() -> Path:
    # backend/chessvision/config.py -> repository root /resources
    here = Path(__file__).resolve()
    candidates = [
        here.parents[2] / "resources",  # source checkout
        here.parents[1] / "resources",  # packaged next to the package
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class AppConfig:
    data_dir: Path = field(default_factory=_default_data_dir)
    resources_dir: Path = field(default_factory=_default_resources_dir)
    host: str = "127.0.0.1"
    port: int = 0
    api_token: str = ""
    admin_token: str = ""
    stockfish_path: str | None = None
    claude_model: str = DEFAULT_CLAUDE_MODEL
    anthropic_api_key: str | None = None
    ui_pid: int | None = None
    log_level: str = "INFO"
    allowed_origins: tuple[str, ...] = ()
    dev_mode: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chessvision.sqlite3"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.backup_dir, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "AppConfig":
        cfg = cls()
        if os.environ.get("CHESSVISION_DATA_DIR"):
            cfg.data_dir = Path(os.environ["CHESSVISION_DATA_DIR"])
        if os.environ.get("CHESSVISION_RESOURCES_DIR"):
            cfg.resources_dir = Path(os.environ["CHESSVISION_RESOURCES_DIR"])
        cfg.host = "127.0.0.1"  # never bind to external interfaces
        cfg.port = int(os.environ.get("CHESSVISION_PORT", "0") or 0)
        cfg.dev_mode = _env_bool("CHESSVISION_DEV")
        cfg.api_token = os.environ.get("CHESSVISION_API_TOKEN", "")
        cfg.admin_token = os.environ.get("CHESSVISION_ADMIN_TOKEN", "")
        if not cfg.api_token:
            # A random token still protects the API from other local web pages.
            cfg.api_token = "dev-token" if cfg.dev_mode else secrets.token_urlsafe(32)
        if not cfg.admin_token:
            cfg.admin_token = secrets.token_urlsafe(32)
        cfg.stockfish_path = os.environ.get("STOCKFISH_PATH") or None
        cfg.claude_model = os.environ.get("CHESSVISION_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)
        cfg.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY") or None
        pid = os.environ.get("CHESSVISION_UI_PID")
        cfg.ui_pid = int(pid) if pid and pid.isdigit() else None
        cfg.log_level = os.environ.get("CHESSVISION_LOG_LEVEL", "INFO").upper()
        origins = os.environ.get("CHESSVISION_ALLOWED_ORIGINS", "")
        cfg.allowed_origins = tuple(o.strip() for o in origins.split(",") if o.strip())
        return cfg
