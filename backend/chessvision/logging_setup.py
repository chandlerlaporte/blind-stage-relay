"""Logging configuration: rotating file log plus stderr."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

_CONFIGURED = False


class _RedactingFilter(logging.Filter):
    """Best-effort redaction of anything that looks like an Anthropic key."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "sk-ant-" in msg:
            import re

            record.msg = re.sub(r"sk-ant-[A-Za-z0-9_\-]+", "sk-ant-***", msg)
            record.args = ()
        return True


def configure_logging(log_dir: Path | None, level: str = "INFO") -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    redact = _RedactingFilter()
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    stream.addFilter(redact)
    root.addHandler(stream)
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            log_dir / "backend.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        fh.addFilter(redact)
        root.addHandler(fh)
    # The Anthropic SDK and httpx can be chatty at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("chess.engine").setLevel(logging.WARNING)
    _CONFIGURED = True
