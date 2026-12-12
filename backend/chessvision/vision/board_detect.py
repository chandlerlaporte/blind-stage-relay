"""Locate an axis-aligned chessboard in a screenshot.

Approach (no assumptions about theme, size or scaling):

1. Edge-line profiles: for every column, count rows whose horizontal gradient
   exceeds a small threshold (and likewise for rows). Square boundaries are
   long straight edges, so they produce tall, sharp peaks.
2. Lattice search: for each candidate board size L, find the offset where the
   nine grid lines (offset + k*L/8) hit peaks while the eight square centres do
   not. Rows and columns are searched independently and combined per L.
3. Refinement: profiles are recomputed inside the candidate region only, at
   full resolution, and the lattice is searched again locally.
4. Verification: square border colours must alternate in a checker pattern.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

MIN_BOARD_PX = 96
DETECT_MAX_DIM = 1000


@dataclass
class BoardLocation:
    x: float
    y: float
    size: float
    confidence: float
    line_score: float
    checker_score: float

    @property
    def square(self) -> float:
        return self.size / 8.0

    def square_rect(self, row: int, col: int) -> tuple[int, int, int, int]:
        s = self.square
        x0 = int(round(self.x + col * s))
        y0 = int(round(self.y + row * s))
        x1 = int(round(self.x + (col + 1) * s))
        y1 = int(round(self.y + (row + 1) * s))
        return x0, y0, x1, y1

    def to_dict(self) -> dict:
        return {
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "size": round(self.size, 1),
            "confidence": round(self.confidence, 3),
            "line_score": round(self.line_score, 3),
            "checker_score": round(self.checker_score, 3),
        }


def _gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def edge_profiles(gray: np.ndarray, thresh: float = 40.0) -> tuple[np.ndarray, np.ndarray]:
    """Per-column and per-row counts of strong straight-edge pixels."""
    g = gray.astype(np.float32)
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
    # Non-maximum suppression across the edge direction keeps lines one pixel wide.
    gx_nms = (gx >= np.roll(gx, 1, axis=1)) & (gx >= np.roll(gx, -1, axis=1)) & (gx > thresh)
    gy_nms = (gy >= np.roll(gy, 1, axis=0)) & (gy >= np.roll(gy, -1, axis=0)) & (gy > thresh)
    # Fractions of rows/columns, so scores are comparable across image sizes.
    px = gx_nms.sum(axis=0).astype(np.float32) / max(1, g.shape[0])
    py = gy_nms.sum(axis=1).astype(np.float32) / max(1, g.shape[1])
    return px, py


def lattice_scores(profile: np.ndarray, sizes: np.ndarray, x0_range: tuple[int, int] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """For each size L, the best lattice offset and its normalised score."""
    n = len(profile)
    # light smoothing tolerates sub-pixel line positions
    prof = np.convolve(profile, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
    padded = np.concatenate([prof, np.zeros(int(sizes.max()) + 4, dtype=np.float32)])
    best_scores = np.full(len(sizes), -1e9, dtype=np.float32)
    best_x0 = np.zeros(len(sizes), dtype=np.int64)
    lo, hi = x0_range if x0_range else (0, n)
    for i, L in enumerate(sizes):
        last = min(hi, n - L + 2)
        if last <= lo:
            continue
        x0 = np.arange(lo, last)
        inner = np.zeros(len(x0), dtype=np.float32)
        for k in range(1, 8):
            inner += padded[x0 + int(round(k * L / 8))]
        outer = padded[x0] + padded[x0 + int(L)]
        mids = np.zeros(len(x0), dtype=np.float32)
        for k in range(8):
            mids += padded[x0 + int(round((k + 0.5) * L / 8))]
        score = inner / 7.0 + 0.35 * outer / 2.0 - mids / 8.0
        j = int(np.argmax(score))
        best_scores[i] = score[j]
        best_x0[i] = x0[j]
    return best_scores, best_x0


def _ring_medians(img_lab: np.ndarray, x: float, y: float, size: float) -> np.ndarray:
    """Median Lab colour of each square's border ring (8x8x3)."""
    s = size / 8.0
    out = np.zeros((8, 8, 3), dtype=np.float32)
    inset_a = max(1, int(s * 0.04))
    inset_b = max(inset_a + 1, int(s * 0.16))
    for r in range(8):
        for c in range(8):
            x0, y0 = int(round(x + c * s)), int(round(y + r * s))
            x1, y1 = int(round(x + (c + 1) * s)), int(round(y + (r + 1) * s))
            sq = img_lab[y0:y1, x0:x1]
            if sq.size == 0:
                continue
            h, w = sq.shape[:2]
            strips = [
                sq[inset_a:inset_b, int(w * 0.25) : int(w * 0.75)],
                sq[h - inset_b : h - inset_a, int(w * 0.25) : int(w * 0.75)],
                sq[int(h * 0.25) : int(h * 0.75), inset_a:inset_b],
                sq[int(h * 0.25) : int(h * 0.75), w - inset_b : w - inset_a],
            ]
            px = np.concatenate([st.reshape(-1, 3) for st in strips if st.size])
            out[r, c] = np.median(px, axis=0) if len(px) else 0
    return out


def checker_score(img_bgr: np.ndarray, x: float, y: float, size: float, lab: np.ndarray | None = None) -> float:
    h, w = img_bgr.shape[:2]
    if x < -2 or y < -2 or x + size > w + 2 or y + size > h + 2 or size < MIN_BOARD_PX * 0.5:
        return 0.0
    if lab is None:
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    rings = _ring_medians(lab, max(0.0, x), max(0.0, y), min(size, w - max(0.0, x), h - max(0.0, y)))
    parity = (np.add.outer(np.arange(8), np.arange(8)) % 2).astype(bool)
    a = rings[~parity].reshape(-1, 3)
    b = rings[parity].reshape(-1, 3)
    ca, cb = np.median(a, axis=0), np.median(b, axis=0)
    sep = float(np.linalg.norm(ca - cb))
    if sep < 8.0:
        return 0.0
    da_own = np.linalg.norm(a - ca, axis=1)
    da_other = np.linalg.norm(a - cb, axis=1)
    db_own = np.linalg.norm(b - cb, axis=1)
    db_other = np.linalg.norm(b - ca, axis=1)
    lim = 0.6 * sep
    consistent = (np.sum((da_own < da_other) & (da_own < lim)) + np.sum((db_own < db_other) & (db_own < lim))) / 64.0
    return float(consistent * min(1.0, sep / 25.0))


def _refine(gray: np.ndarray, x: float, y: float, L: float, span: float) -> tuple[float, float, float, float]:
    """Local re-search of the lattice using profiles restricted to the board area."""
    h, w = gray.shape
    pad = int(max(4, L * 0.08))
    y0, y1 = max(0, int(y) - pad), min(h, int(y + L) + pad)
    x0, x1 = max(0, int(x) - pad), min(w, int(x + L) + pad)
    sub_rows = gray[y0:y1, :]
    sub_cols = gray[:, x0:x1]
    px, _ = edge_profiles(sub_rows)
    _, py = edge_profiles(sub_cols)
    Lmin = max(MIN_BOARD_PX // 2, int(L * (1 - span)))
    Lmax = min(min(h, w) + 1, int(L * (1 + span)) + 1)
    sizes = np.arange(Lmin, Lmax + 1)
    rx = (max(0, int(x - L * 0.08)), min(w, int(x + L * 0.08) + 2))
    ry = (max(0, int(y - L * 0.08)), min(h, int(y + L * 0.08) + 2))
    sx, bx = lattice_scores(px, sizes, rx)
    sy, by = lattice_scores(py, sizes, ry)
    total = sx + sy
    i = int(np.argmax(total))
    return float(bx[i]), float(by[i]), float(sizes[i]), float(total[i] / 2)


def _nms_maps(gray: np.ndarray, thresh: float = 40.0) -> tuple[np.ndarray, np.ndarray]:
    g = gray.astype(np.float32)
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
    vx = (gx >= np.roll(gx, 1, axis=1)) & (gx >= np.roll(gx, -1, axis=1)) & (gx > thresh)
    vy = (gy >= np.roll(gy, 1, axis=0)) & (gy >= np.roll(gy, -1, axis=0)) & (gy > thresh)
    return vx, vy


def _candidates(gray: np.ndarray, Lmin: int) -> list[tuple[float, float, float, float]]:
    """Coarse (x, y, L, score) candidates from banded lattice searches.

    Column profiles are computed over horizontal bands of several heights so a
    small board in a large screenshot is not drowned out by unrelated UI edges.
    """
    H, W = gray.shape
    vx, vy = _nms_maps(gray)
    cum_x = np.vstack([np.zeros((1, W), np.float32), np.cumsum(vx, axis=0, dtype=np.float32)])
    cum_y = np.hstack([np.zeros((H, 1), np.float32), np.cumsum(vy, axis=1, dtype=np.float32)])
    Lmax_all = min(H, W) + 1
    out: list[tuple[float, float, float, float]] = []
    for frac in (1.0, 0.5, 1 / 3, 0.2):
        hb = int(H * frac)
        if hb < Lmin:
            continue
        step = max(1, hb // 2)
        for y_start in range(0, H - hb + 1, step):
            prof = (cum_x[y_start + hb] - cum_x[y_start]) / hb
            lo = Lmin if frac == 1.0 else max(Lmin, int(0.55 * hb))
            hi = min(Lmax_all, int(1.9 * hb) + 1)
            if hi <= lo:
                continue
            sizes = np.arange(lo, hi + 1)
            sx, bx = lattice_scores(prof, sizes)
            order = np.argsort(-sx)
            taken: list[int] = []
            for i in order[:12]:
                if sx[i] <= 0:
                    break
                if all(abs(sizes[i] - sizes[j]) > max(3, 0.03 * sizes[j]) for j in taken):
                    taken.append(int(i))
                if len(taken) >= 2:
                    break
            for i in taken:
                L, x0 = int(sizes[i]), int(bx[i])
                x1 = min(W, x0 + L)
                stripe = (cum_y[:, x1] - cum_y[:, x0]) / max(1, x1 - x0)
                sizes2 = np.arange(max(Lmin, int(L * 0.97)), min(Lmax_all, int(L * 1.03) + 1) + 1)
                sy, by = lattice_scores(stripe, sizes2)
                j = int(np.argmax(sy))
                out.append((float(x0), float(by[j]), float((L + sizes2[j]) / 2), float(sx[i] + sy[j])))
    # de-duplicate overlapping candidates, keep the strongest
    out.sort(key=lambda c: -c[3])
    kept: list[tuple[float, float, float, float]] = []
    for c in out:
        dup = False
        for k in kept:
            if abs(c[0] - k[0]) < 0.08 * k[2] and abs(c[1] - k[1]) < 0.08 * k[2] and abs(c[2] - k[2]) < 0.06 * k[2]:
                dup = True
                break
        if not dup:
            kept.append(c)
        if len(kept) >= 10:
            break
    return kept


def detect_board(img_bgr: np.ndarray, hint: BoardLocation | None = None) -> BoardLocation | None:
    """Find the most board-like square region. Returns None when nothing convincing is found."""
    if img_bgr is None or img_bgr.size == 0:
        return None
    if img_bgr.ndim == 2:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_GRAY2BGR)
    elif img_bgr.shape[2] == 4:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_BGRA2BGR)
    H, W = img_bgr.shape[:2]
    if min(H, W) < MIN_BOARD_PX:
        return None

    if hint is not None:
        cs = checker_score(img_bgr, hint.x, hint.y, hint.size)
        if cs > 0.8:
            return BoardLocation(hint.x, hint.y, hint.size, min(1.0, cs), hint.line_score, cs)

    scale = min(1.0, DETECT_MAX_DIM / max(H, W))
    small = cv2.resize(img_bgr, (int(W * scale), int(H * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else img_bgr
    cands = _candidates(_gray(small), max(int(MIN_BOARD_PX * scale), 48))

    gray_full = _gray(img_bgr)
    lab_full = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    best: BoardLocation | None = None
    for cx, cy, cL, _score in cands:
        x, y, L = cx / scale, cy / scale, cL / scale
        rx, ry, rL, line = _refine(gray_full, x, y, L, span=0.04 if scale < 1 else 0.02)
        # A lattice shifted by one square often fits the grid lines equally well;
        # the checker test on the square colours decides.
        s = rL / 8.0
        options = []
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                ox, oy = rx + dx * s, ry + dy * s
                if ox < -2 or oy < -2 or ox + rL > W + 2 or oy + rL > H + 2:
                    continue
                options.append((checker_score(img_bgr, ox, oy, rL, lab_full) - 0.01 * (abs(dx) + abs(dy)), ox, oy))
        if not options:
            continue
        cs, ox, oy = max(options)
        if cs <= 0:
            continue
        line_norm = float(np.clip(line / 0.6, 0, 1))
        conf = float(np.clip(0.55 * cs + 0.45 * line_norm, 0, 1))
        cand = BoardLocation(ox, oy, rL, conf, line, cs)
        if best is None or cand.confidence > best.confidence + 0.02 or (
            abs(cand.confidence - best.confidence) <= 0.02 and cand.size > best.size
        ):
            best = cand
    if best is None or best.checker_score < 0.55:
        return None
    return best
