"""Cheap frame-difference gate so recognition only runs when the picture changes."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

SIG_MAX_SIDE = 320
CELL = 8  # differences are averaged over 8x8-pixel cells of the signature


def signature(img_bgr: np.ndarray, max_side: int = SIG_MAX_SIDE) -> np.ndarray:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    h, w = gray.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    size = (max(CELL, int(round(w * scale))), max(CELL, int(round(h * scale))))
    return cv2.resize(gray, size, interpolation=cv2.INTER_AREA).astype(np.float32)


def difference(a: np.ndarray, b: np.ndarray) -> float:
    """Largest mean absolute difference over local cells.

    A single moved piece changes only a small area of the frame, so a global
    mean would miss it; the per-cell maximum does not.
    """
    d = np.abs(a - b)
    ny, nx = a.shape[0] // CELL, a.shape[1] // CELL
    cells = d[: ny * CELL, : nx * CELL].reshape(ny, CELL, nx, CELL).mean(axis=(1, 3))
    return float(cells.max())


@dataclass
class FrameChangeDetector:
    """Reports 'changing', 'settled' or 'unchanged' for each captured frame.

    'settled' is reported once per new picture: after ``stable_frames`` identical
    consecutive frames (animations and drags finished) that differ from the last
    settled picture. Everything else is either 'changing' or 'unchanged'.
    """

    threshold: float = 3.0
    stable_frames: int = 2
    _last: np.ndarray | None = None
    _settled: np.ndarray | None = None
    _stable: int = 0

    def reset(self) -> None:
        self._last = None
        self._settled = None
        self._stable = 0

    def update(self, img_bgr: np.ndarray) -> str:
        sig = signature(img_bgr)
        if self._last is None or self._last.shape != sig.shape:
            self._stable = 1
        else:
            self._stable = 1 if difference(sig, self._last) > self.threshold else self._stable + 1
        self._last = sig
        if self._stable >= self.stable_frames:
            if self._settled is None or difference(sig, self._settled) > self.threshold:
                self._settled = sig
                return "settled"
            return "unchanged"
        return "changing"
