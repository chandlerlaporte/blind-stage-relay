"""Screen capture via mss (DXGI/GDI on Windows), one mss instance per thread."""

from __future__ import annotations

import threading

import cv2
import numpy as np

_local = threading.local()


class CaptureError(RuntimeError):
    pass


def _sct():
    sct = getattr(_local, "sct", None)
    if sct is None:
        try:
            import mss
        except ImportError as exc:  # pragma: no cover
            raise CaptureError("Screen capture library (mss) is not installed.") from exc
        try:
            sct = mss.mss()
        except Exception as exc:  # noqa: BLE001 - no display, permission problems, ...
            raise CaptureError(f"Screen capture is unavailable: {exc}") from exc
        _local.sct = sct
    return sct


def monitors() -> list[dict]:
    try:
        mons = _sct().monitors
    except CaptureError:
        return []
    return [{"index": i, **m} for i, m in enumerate(mons) if i > 0]


def grab(region: dict) -> np.ndarray:
    """Capture a region given in physical screen pixels: left, top, width, height."""
    left, top = int(region["left"]), int(region["top"])
    width, height = int(region["width"]), int(region["height"])
    if width < 32 or height < 32 or width > 16384 or height > 16384:
        raise CaptureError("Capture region has an invalid size.")
    try:
        shot = _sct().grab({"left": left, "top": top, "width": width, "height": height})
    except CaptureError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CaptureError(f"Capture failed: {exc}") from exc
    arr = np.asarray(shot)  # BGRA
    return cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)


def grab_monitor(index: int = 1) -> tuple[np.ndarray, dict]:
    mons = _sct().monitors
    if index < 1 or index >= len(mons):
        raise CaptureError("Unknown monitor.")
    m = mons[index]
    return grab(m), dict(m)
