"""Per-square feature extraction: background, occupancy, piece colour and shape."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .board_detect import BoardLocation

N = 64  # normalised square size in pixels
SHAPE = 32  # normalised silhouette size


def _masks() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:N, 0:N]
    corner = int(N * 0.26)
    corners = ((xx < corner) & (yy < corner)) | ((xx >= N - corner) & (yy < corner)) | (
        (xx < corner) & (yy >= N - corner)
    ) | ((xx >= N - corner) & (yy >= N - corner))
    a, b = int(N * 0.04), int(N * 0.15)
    ring = ((yy >= a) & (yy < b)) | ((yy >= N - b) & (yy < N - a)) | ((xx >= a) & (xx < b)) | ((xx >= N - b) & (xx < N - a))
    ring &= ~corners
    inner = (xx >= int(N * 0.06)) & (xx < N - int(N * 0.06)) & (yy >= int(N * 0.04)) & (yy < N - int(N * 0.04))
    # The full piece area excludes the tiny corner zones where coordinate labels live.
    label = int(N * 0.2)
    labels = ((xx < label) & (yy < label)) | ((xx >= N - label) & (yy >= N - label))
    piece_area = inner & ~labels
    return ring, piece_area, corners


RING, PIECE_AREA, CORNERS = _masks()
CENTER = np.zeros((N, N), bool)
CENTER[int(N * 0.22) : int(N * 0.8), int(N * 0.25) : int(N * 0.75)] = True


@dataclass
class SquareFeatures:
    row: int
    col: int
    bg_lab: np.ndarray
    occupancy: float
    center_occupancy: float
    interior_lum: float | None
    shape: np.ndarray | None  # SHAPE x SHAPE float32 silhouette (bbox-normalised)
    gray: np.ndarray | None  # SHAPE x SHAPE float32 normalised luminance inside the silhouette
    aspect: float
    h_frac: float
    w_frac: float
    noise: float


def square_crops(img_bgr: np.ndarray, loc: BoardLocation) -> list[np.ndarray]:
    H, W = img_bgr.shape[:2]
    crops = []
    for r in range(8):
        for c in range(8):
            x0, y0, x1, y1 = loc.square_rect(r, c)
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(W, x1), min(H, y1)
            crop = img_bgr[y0:y1, x0:x1]
            if crop.size == 0:
                crop = np.zeros((N, N, 3), np.uint8)
            crops.append(cv2.resize(crop, (N, N), interpolation=cv2.INTER_AREA))
    return crops


def normalise_silhouette(mask: np.ndarray) -> tuple[np.ndarray | None, float, float, float, tuple[int, int, int, int] | None]:
    """Crop a binary mask to its bounding box and fit it into SHAPE x SHAPE (aspect preserved)."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 12:
        return None, 1.0, 0.0, 0.0, None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    h, w = y1 - y0, x1 - x0
    crop = mask[y0:y1, x0:x1].astype(np.float32)
    scale = (SHAPE - 2) / max(h, w)
    nh, nw = max(1, int(round(h * scale))), max(1, int(round(w * scale)))
    resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    out = np.zeros((SHAPE, SHAPE), np.float32)
    oy, ox = (SHAPE - nh) // 2, (SHAPE - nw) // 2
    out[oy : oy + nh, ox : ox + nw] = resized
    return out, h / max(1, w), h / mask.shape[0], w / mask.shape[1], (y0, y1, x0, x1)


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    m = mask.astype(np.uint8) * 255
    h, w = m.shape
    flood = m.copy()
    ff = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, ff, (0, 0), 255)
    holes = cv2.bitwise_not(flood)
    return (m | holes) > 0


def extract_features(crop_bgr: np.ndarray, row: int, col: int) -> SquareFeatures:
    lab = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    ring_px = lab[RING]
    bg = np.median(ring_px, axis=0)
    dist_ring = np.linalg.norm(ring_px - bg, axis=1)
    noise = float(np.median(dist_ring) + 1.4826 * np.median(np.abs(dist_ring - np.median(dist_ring))))
    dist = np.linalg.norm(lab - bg, axis=2)
    thresh = max(16.0, 3.5 * noise)
    fg = (dist > thresh) & PIECE_AREA
    fg = cv2.morphologyEx(fg.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
    occupancy = float(fg.sum() / PIECE_AREA.sum())
    center_occ = float((fg & CENTER).sum() / CENTER.sum())

    shape = gray = None
    interior = None
    aspect = h_frac = w_frac = 0.0
    if occupancy > 0.04:
        # Keep components that touch the central region (drops arrows/labels at the edges).
        n, labels, stats, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)
        keep = np.zeros_like(fg)
        for i in range(1, n):
            comp = labels == i
            if (comp & CENTER).any() and stats[i, cv2.CC_STAT_AREA] >= 8:
                keep |= comp
        if keep.sum() >= 12:
            filled = _fill_holes(keep)
            shape, aspect, h_frac, w_frac, bbox = normalise_silhouette(filled)
            # Piece colour from foreground pixels only (filled holes may contain background):
            # blend the eroded-interior median with the upper quartile, which is robust to white
            # pieces with heavy dark detailing and to dark pieces with small highlights.
            lum_all = lab[..., 0]
            er = cv2.erode(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
            if er.sum() < 10:
                er = keep
            interior = 0.5 * float(np.median(lum_all[er])) + 0.5 * float(np.percentile(lum_all[keep], 75))
            if bbox is not None:
                y0, y1, x0, x1 = bbox
                lum = lab[..., 0][y0:y1, x0:x1].copy()
                m = filled[y0:y1, x0:x1]
                vals = lum[m]
                mu, sd = float(vals.mean()), float(vals.std() + 1e-3)
                lum = np.where(m, (lum - mu) / sd, 0.0).astype(np.float32)
                g, *_ = _fit(lum)
                gray = g
    return SquareFeatures(row, col, bg, occupancy, center_occ, interior, shape, gray, aspect, h_frac, w_frac, noise)


def _fit(arr: np.ndarray) -> tuple[np.ndarray]:
    h, w = arr.shape
    scale = (SHAPE - 2) / max(h, w)
    nh, nw = max(1, int(round(h * scale))), max(1, int(round(w * scale)))
    resized = cv2.resize(arr, (nw, nh), interpolation=cv2.INTER_AREA)
    out = np.zeros((SHAPE, SHAPE), np.float32)
    oy, ox = (SHAPE - nh) // 2, (SHAPE - nw) // 2
    out[oy : oy + nh, ox : ox + nw] = resized
    return (out,)


def board_features(img_bgr: np.ndarray, loc: BoardLocation) -> list[SquareFeatures]:
    return [extract_features(crop, i // 8, i % 8) for i, crop in enumerate(square_crops(img_bgr, loc))]
