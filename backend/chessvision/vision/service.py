"""Vision service: template banks, calibration profiles and recognition entry points."""

from __future__ import annotations

import asyncio
import base64
import logging
from pathlib import Path

import cv2
import numpy as np

from ..database import Repositories
from ..settings_service import SettingsService
from .board_detect import BoardLocation
from .recognizer import Recognizer
from .synthetic import available_fonts, bundled_font
from .templates import TemplateBank, generic_bank

log = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 15_000_000


class VisionError(ValueError):
    pass


def decode_image(data: bytes) -> np.ndarray:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise VisionError("Image is empty or larger than 15 MB.")
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise VisionError("The file is not a supported image (PNG, JPEG, BMP, WebP).")
    if img.shape[0] * img.shape[1] > 40_000_000:
        raise VisionError("Image dimensions are too large.")
    return img


def decode_data_url(data_url: str) -> np.ndarray:
    if "," in data_url[:100]:
        data_url = data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_url, validate=True)
    except ValueError as exc:
        raise VisionError("Invalid base64 image data.") from exc
    return decode_image(raw)


def encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise VisionError("Could not encode image.")
    return buf.tobytes()


class VisionService:
    def __init__(self, repos: Repositories, settings: SettingsService, resources_dir: Path):
        self.repos = repos
        self.settings = settings
        fonts = []
        b = bundled_font(resources_dir)
        if b:
            fonts.append(b)
        for f in available_fonts():
            if f not in fonts and not f.endswith("DejaVuSans.ttf"):
                fonts.append(f)
        self.generic = generic_bank(fonts)
        self._calibrated: TemplateBank | None = None
        self._calibrated_id: int | None = None
        self.last_location: BoardLocation | None = None
        log.info("Generic template bank: %d templates from %d fonts", len(self.generic.templates), len(fonts))

    def _active_bank(self) -> TemplateBank | None:
        pid = self.settings.get().active_vision_profile_id
        if pid is None:
            self._calibrated, self._calibrated_id = None, None
            return None
        if pid != self._calibrated_id:
            row = self.repos.vision_profiles.get(pid)
            if row is None:
                self._calibrated, self._calibrated_id = None, None
                return None
            self._calibrated = TemplateBank.from_bytes(row["templates"])
            self._calibrated_id = pid
        return self._calibrated

    def recognizer(self) -> Recognizer:
        return Recognizer(self.generic, self._active_bank())

    def recognize_sync(self, img: np.ndarray, use_hint: bool = False, default_turn: str = "w") -> dict:
        s = self.settings.get()
        rec = self.recognizer()
        res = rec.recognize(img, s.orientation_mode, self.last_location if use_hint else None, default_turn)
        if res.get("status") in ("ok", "invalid"):
            loc = res["location"]
            self.last_location = BoardLocation(loc["x"], loc["y"], loc["size"], loc["confidence"], loc["line_score"], loc["checker_score"])
            res["needs_confirmation"] = bool(
                res["status"] != "ok"
                or res["confidence"] < s.confidence_threshold
                or (s.orientation_mode == "auto" and res["orientation_confidence"] < 0.3 and res["orientation_source"] != "calibration_default")
            )
            res["profile_id"] = self._calibrated_id
        return res

    async def recognize(self, img: np.ndarray, use_hint: bool = False, default_turn: str = "w") -> dict:
        return await asyncio.to_thread(self.recognize_sync, img, use_hint, default_turn)

    async def calibrate(self, img: np.ndarray, name: str, orientation: str = "auto") -> dict:
        rec = Recognizer(self.generic)
        bank, info = await asyncio.to_thread(rec.calibrate, img, orientation)
        pid = self.repos.vision_profiles.save(name, bank.to_bytes(), {**bank.meta, "self_check": info["self_check"]})
        self.settings.update({"active_vision_profile_id": pid})
        self._calibrated_id = None  # force reload
        return {"profile_id": pid, "name": name, **info}
