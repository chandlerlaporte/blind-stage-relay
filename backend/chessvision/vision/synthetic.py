"""Render synthetic chessboard screenshots.

Used by the automated vision tests, by the setup wizard's recognition test, and
by demo mode. Boards are drawn from Unicode chess glyphs of locally available
fonts with configurable themes, sizes, orientation, last-move highlights and
coordinate labels, optionally embedded in a cluttered "browser" frame.
"""

from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path

import chess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

THEMES = {
    "green": ((238, 238, 210), (118, 150, 86)),
    "brown": ((240, 217, 181), (181, 136, 99)),
    "blue": ((222, 227, 230), (140, 162, 173)),
    "gray": ((200, 200, 200), (120, 120, 120)),
    "purple": ((239, 239, 239), (136, 119, 183)),
    "wood": ((232, 200, 150), (160, 110, 70)),
}
HIGHLIGHT = (247, 236, 116)  # translucent yellow last-move highlight

FILLED = {chess.KING: "\u265a", chess.QUEEN: "\u265b", chess.ROOK: "\u265c", chess.BISHOP: "\u265d", chess.KNIGHT: "\u265e", chess.PAWN: "\u265f"}
OUTLINE = {chess.KING: "\u2654", chess.QUEEN: "\u2655", chess.ROOK: "\u2656", chess.BISHOP: "\u2657", chess.KNIGHT: "\u2658", chess.PAWN: "\u2659"}

FONT_CANDIDATES = [
    "DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    "C:/Windows/Fonts/seguisym.ttf",
]


def bundled_font(resources_dir: Path | None = None) -> str | None:
    paths = []
    if resources_dir:
        paths.append(str(resources_dir / "assets" / "fonts" / "DejaVuSans.ttf"))
    here = Path(__file__).resolve()
    paths.append(str(here.parents[3] / "resources" / "assets" / "fonts" / "DejaVuSans.ttf"))
    paths.extend(FONT_CANDIDATES[1:])
    for p in paths:
        if Path(p).is_file():
            return p
    return None


def available_fonts() -> list[str]:
    out = []
    for p in FONT_CANDIDATES[1:]:
        if Path(p).is_file():
            out.append(p)
    b = bundled_font()
    if b and b not in out:
        out.insert(0, b)
    return out


@lru_cache(maxsize=64)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def _blend(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(int(round(x * (1 - t) + y * t)) for x, y in zip(a, b))


def render_board(
    fen: str,
    size: int = 480,
    theme: str = "green",
    font_path: str | None = None,
    flipped: bool = False,
    highlight: tuple[str, str] | None = None,
    coords: bool = True,
    piece_scale: float = 0.82,
    white_fill: tuple = (250, 250, 250),
    black_fill: tuple = (35, 35, 35),
    texture: float = 0.0,
    seed: int = 0,
) -> np.ndarray:
    """Return a BGR image (size x size) of the position."""
    board = chess.Board(fen)
    light, dark = THEMES.get(theme, THEMES["green"])
    font_path = font_path or bundled_font()
    if font_path is None:
        raise RuntimeError("No font with chess glyphs is available")
    s = size / 8.0
    img = Image.new("RGB", (size, size), light)
    draw = ImageDraw.Draw(img)
    hl = set()
    if highlight:
        hl = {chess.parse_square(highlight[0]), chess.parse_square(highlight[1])}
    for r in range(8):
        for c in range(8):
            sq = chess.square(7 - c, r) if flipped else chess.square(c, 7 - r)
            base = light if (r + c) % 2 == 0 else dark
            if sq in hl:
                base = _blend(base, HIGHLIGHT, 0.5)
            x0, y0 = c * s, r * s
            draw.rectangle([round(x0), round(y0), round(x0 + s) - 1, round(y0 + s) - 1], fill=base)
    if texture > 0:
        rng = np.random.default_rng(seed)
        arr = np.asarray(img).astype(np.float32)
        noise = rng.normal(0, texture, arr.shape[:2])[..., None]
        streaks = np.sin(np.linspace(0, 40, size))[None, :, None] * texture * 0.6
        arr = np.clip(arr + noise + streaks, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)
        draw = ImageDraw.Draw(img)
    if coords:
        cf = _font(font_path, max(8, int(s * 0.18)))
        for i in range(8):
            rank_label = str(i + 1) if flipped else str(8 - i)
            file_label = "hgfedcba"[i] if flipped else "abcdefgh"[i]
            col_rank = dark if i % 2 == 0 else light
            draw.text((s * 0.05, i * s + s * 0.03), rank_label, fill=col_rank, font=cf)
            col_file = light if i % 2 == 0 else dark
            draw.text(((i + 1) * s - s * 0.2, size - s * 0.25), file_label, fill=col_file, font=cf)
    pf = _font(font_path, max(8, int(s * piece_scale)))
    for sq, piece in board.piece_map().items():
        f, rk = chess.square_file(sq), chess.square_rank(sq)
        c, r = (7 - f, rk) if flipped else (f, 7 - rk)
        cx, cy = (c + 0.5) * s, (r + 0.5) * s
        filled, outline = FILLED[piece.piece_type], OUTLINE[piece.piece_type]
        bbox = pf.getbbox(filled)
        gx = cx - (bbox[0] + bbox[2]) / 2
        gy = cy - (bbox[1] + bbox[3]) / 2
        if piece.color == chess.WHITE:
            draw.text((gx, gy), filled, fill=white_fill, font=pf)
            draw.text((gx, gy), outline, fill=(20, 20, 20), font=pf)
        else:
            draw.text((gx, gy), filled, fill=black_fill, font=pf)
            draw.text((gx, gy), outline, fill=(10, 10, 10), font=pf)
    return np.asarray(img)[:, :, ::-1].copy()


def embed_in_screenshot(
    board_bgr: np.ndarray,
    canvas: tuple[int, int] = (1280, 800),
    offset: tuple[int, int] = (180, 120),
    dark_ui: bool = True,
    seed: int = 1,
) -> np.ndarray:
    """Place a board inside a fake browser window with sidebars, text and buttons."""
    rng = random.Random(seed)
    W, H = canvas
    bg = (49, 46, 43) if dark_ui else (245, 245, 245)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    bar = (32, 32, 32) if dark_ui else (222, 222, 222)
    d.rectangle([0, 0, W, 60], fill=bar)
    d.rectangle([10, 15, W - 300, 45], fill=(70, 70, 70) if dark_ui else (255, 255, 255))
    txt = (200, 200, 200) if dark_ui else (40, 40, 40)
    for i in range(12):
        y = 80 + i * 50
        d.rectangle([10, y, 150, y + 30], fill=(60, 60, 60) if dark_ui else (230, 230, 230))
        d.text((20, y + 8), f"Menu item {i}", fill=txt)
    bh, bw = board_bgr.shape[:2]
    ox, oy = offset
    side_x = ox + bw + 40
    if side_x < W - 100:
        d.rectangle([side_x, oy, W - 20, oy + bh], fill=(39, 37, 34) if dark_ui else (255, 255, 255))
        for i in range(20):
            d.text((side_x + 10, oy + 10 + i * 22), f"{i + 1}. e4 e5 Nf3 Nc6 {rng.randint(0, 99)}", fill=txt)
    d.text((ox, oy - 28), "Opponent (1500)", fill=txt)
    d.text((ox, oy + bh + 8), "You (1480)", fill=txt)
    arr = np.asarray(img)[:, :, ::-1].copy()
    arr[oy : oy + bh, ox : ox + bw] = board_bgr
    return arr
