"""Piece template banks and matching.

Two kinds of bank:

* ``generic``: silhouettes rendered from Unicode chess glyphs of bundled/system
  fonts. Works on any piece set with moderate accuracy (shape-only).
* ``calibrated``: silhouettes, aspect, height and luminance patterns captured
  from the user's own board in the starting position (one-click calibration).
  These match the user's theme and piece style closely.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field

import chess
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .squares import SquareFeatures, normalise_silhouette

TYPES = "pnbrqk"
_FILLED = {"k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}


@dataclass
class Template:
    piece: str  # type letter (lower case); color in `color` for calibrated templates
    color: str | None  # 'w' | 'b' | None (generic)
    shape: np.ndarray
    aspect: float
    h_frac: float = 0.0
    gray: np.ndarray | None = None


@dataclass
class TemplateBank:
    kind: str
    templates: list[Template] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ matching
    def scores(self, feat: SquareFeatures, color: str | None) -> dict[str, float]:
        """Best similarity (0..1) per piece type for this square."""
        if feat.shape is None:
            return {t: 0.0 for t in TYPES}
        a = feat.shape > 0.5
        out = {t: 0.0 for t in TYPES}
        for tpl in self.templates:
            if self.kind == "calibrated" and color and tpl.color and tpl.color != color:
                continue
            b = tpl.shape > 0.5
            inter = np.logical_and(a, b).sum()
            union = np.logical_or(a, b).sum() or 1
            iou = inter / union
            asp = np.exp(-abs(np.log(max(1e-3, feat.aspect) / max(1e-3, tpl.aspect))) * 2.0)
            if self.kind == "calibrated":
                hsim = np.exp(-abs(feat.h_frac - tpl.h_frac) * 6.0)
                g = 0.0
                if feat.gray is not None and tpl.gray is not None:
                    g = float(np.clip(np.corrcoef(feat.gray.ravel(), tpl.gray.ravel())[0, 1], 0, 1))
                s = 0.45 * iou + 0.15 * asp + 0.2 * hsim + 0.2 * g
            else:
                s = 0.8 * iou + 0.2 * asp
            if s > out[tpl.piece]:
                out[tpl.piece] = float(s)
        return out

    # ------------------------------------------------------------------ persistence
    def to_bytes(self) -> bytes:
        buf = io.BytesIO()
        arrays = {}
        meta = {"kind": self.kind, "meta": self.meta, "templates": []}
        for i, t in enumerate(self.templates):
            arrays[f"s{i}"] = t.shape.astype(np.float16)
            if t.gray is not None:
                arrays[f"g{i}"] = t.gray.astype(np.float16)
            meta["templates"].append({"piece": t.piece, "color": t.color, "aspect": t.aspect, "h_frac": t.h_frac, "gray": t.gray is not None})
        arrays["meta"] = np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8)
        np.savez_compressed(buf, **arrays)
        return buf.getvalue()

    @classmethod
    def from_bytes(cls, data: bytes) -> "TemplateBank":
        z = np.load(io.BytesIO(data), allow_pickle=False)
        meta = json.loads(bytes(z["meta"]).decode())
        tpls = []
        for i, t in enumerate(meta["templates"]):
            tpls.append(
                Template(
                    t["piece"], t["color"], z[f"s{i}"].astype(np.float32), float(t["aspect"]), float(t["h_frac"]),
                    z[f"g{i}"].astype(np.float32) if t["gray"] else None,
                )
            )
        return cls(meta["kind"], tpls, meta.get("meta", {}))


def generic_bank(font_paths: list[str]) -> TemplateBank:
    tpls: list[Template] = []
    for path in font_paths:
        try:
            font = ImageFont.truetype(path, 96)
        except OSError:
            continue
        for piece, ch in _FILLED.items():
            img = Image.new("L", (140, 140), 0)
            ImageDraw.Draw(img).text((10, 0), ch, fill=255, font=font)
            mask = np.asarray(img) > 127
            # Fill enclosed holes so glyph and real-piece silhouettes are comparable.
            m = mask.astype(np.uint8) * 255
            flood = m.copy()
            cv2.floodFill(flood, np.zeros((142, 142), np.uint8), (0, 0), 255)
            mask = (m | cv2.bitwise_not(flood)) > 0
            shape, aspect, *_ = normalise_silhouette(mask)
            if shape is not None:
                tpls.append(Template(piece, None, shape, aspect))
    return TemplateBank("generic", tpls, {"fonts": len(font_paths)})


START_LAYOUT = chess.Board().piece_map()


def calibrated_bank(features: list[SquareFeatures], flipped: bool) -> TemplateBank:
    """Build templates from a board showing the standard starting position."""
    tpls: list[Template] = []
    for f in features:
        sq = chess.square(7 - f.col, f.row) if flipped else chess.square(f.col, 7 - f.row)
        piece = START_LAYOUT.get(sq)
        if piece is None or f.shape is None:
            continue
        tpls.append(
            Template(
                piece.symbol().lower(),
                "w" if piece.color == chess.WHITE else "b",
                f.shape.copy(),
                f.aspect,
                f.h_frac,
                f.gray.copy() if f.gray is not None else None,
            )
        )
    return TemplateBank("calibrated", tpls, {"flipped": flipped, "count": len(tpls)})
