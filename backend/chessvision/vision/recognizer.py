"""Board image -> validated FEN with confidence."""

from __future__ import annotations

import logging
import time

import chess
import numpy as np

from ..chesscore.position import infer_castling, validate_fen
from .board_detect import BoardLocation, detect_board
from .squares import SquareFeatures, board_features
from .templates import TemplateBank, calibrated_bank

log = logging.getLogger(__name__)

OCCUPIED = 0.10
OCC_UNSURE_LOW = 0.06
OCC_UNSURE_HIGH = 0.16


def _otsu_split(values: list[float]) -> tuple[float, float]:
    """Threshold splitting 1-D values into two groups, and the gap between group means."""
    v = np.sort(np.asarray(values, dtype=np.float32))
    if len(v) < 2:
        return 128.0, 0.0
    best, thr, gap = -1.0, float(v.mean()), 0.0
    for i in range(1, len(v)):
        a, b = v[:i], v[i:]
        w0, w1 = len(a) / len(v), len(b) / len(v)
        between = w0 * w1 * (a.mean() - b.mean()) ** 2
        if between > best:
            best, thr, gap = between, float((v[i - 1] + v[i]) / 2), float(b.mean() - a.mean())
    return thr, gap


def _softmax(scores: dict[str, float], temp: float = 0.04) -> dict[str, float]:
    keys = list(scores)
    arr = np.array([scores[k] for k in keys], dtype=np.float64) / temp
    arr -= arr.max()
    e = np.exp(arr)
    p = e / e.sum()
    return {k: float(x) for k, x in zip(keys, p)}


def _square_for(row: int, col: int, flipped: bool) -> int:
    return chess.square(7 - col, row) if flipped else chess.square(col, 7 - row)


def infer_orientation(grid: list[list[str | None]]) -> tuple[bool, float]:
    """Return (flipped, confidence). flipped=True means Black is at the bottom."""
    w_rows = [r for r in range(8) for c in range(8) if grid[r][c] and grid[r][c].isupper()]
    b_rows = [r for r in range(8) for c in range(8) if grid[r][c] and grid[r][c].islower()]
    if not w_rows or not b_rows:
        return False, 0.0
    s_rows = np.tanh(((np.mean(w_rows) - np.mean(b_rows)) / 7.0) * 3.0)
    votes = 0
    pairs = 0
    for c in range(8):
        wp = [r for r in range(8) if grid[r][c] == "P"]
        bp = [r for r in range(8) if grid[r][c] == "p"]
        for a in wp:
            for b in bp:
                pairs += 1
                votes += 1 if a > b else -1
    s_pawns = votes / pairs if pairs else 0.0
    k_vote = 0.0
    for r in range(8):
        for c in range(8):
            if grid[r][c] == "K":
                k_vote += 0.5 if r >= 4 else -0.5
            elif grid[r][c] == "k":
                k_vote += 0.5 if r <= 3 else -0.5
    s = 0.5 * s_rows + 0.3 * s_pawns + 0.2 * k_vote
    return bool(s < 0), float(min(1.0, abs(s) * 1.6))


class Recognizer:
    def __init__(self, generic: TemplateBank, calibrated: TemplateBank | None = None):
        self.generic = generic
        self.calibrated = calibrated

    @property
    def bank(self) -> TemplateBank:
        return self.calibrated or self.generic

    # ------------------------------------------------------------------ calibration
    def calibrate(self, img: np.ndarray, orientation: str = "auto") -> tuple[TemplateBank, dict]:
        loc = detect_board(img)
        if loc is None:
            raise ValueError("No chessboard was found in the image.")
        feats = board_features(img, loc)
        occ = [f for f in feats if f.occupancy >= OCCUPIED and f.shape is not None]
        rows_occ = sorted({f.row for f in occ})
        if len(occ) != 32 or rows_occ != [0, 1, 6, 7]:
            raise ValueError(
                f"Calibration needs the standard starting position (found {len(occ)} pieces on rows {rows_occ})."
            )
        if orientation in ("white", "black"):
            flipped = orientation == "black"
        else:
            top = np.median([f.interior_lum for f in occ if f.row <= 1])
            bottom = np.median([f.interior_lum for f in occ if f.row >= 6])
            flipped = bool(top > bottom)  # lighter pieces at the top -> Black at the bottom
        bank = calibrated_bank(feats, flipped)
        bank.meta.update({"board_size_px": round(loc.size), "flipped": flipped})
        # Self-check: the calibrated bank must read the starting position back.
        check = Recognizer(self.generic, bank).recognize(img, "black" if flipped else "white")
        ok = check.get("board_fen") == chess.STARTING_BOARD_FEN
        return bank, {"location": loc.to_dict(), "flipped": flipped, "self_check": ok, "templates": len(bank.templates)}

    # ------------------------------------------------------------------ recognition
    def recognize(
        self,
        img: np.ndarray,
        orientation_mode: str = "auto",
        hint: BoardLocation | None = None,
        default_turn: str = "w",
    ) -> dict:
        t0 = time.perf_counter()
        loc = detect_board(img, hint)
        if loc is None:
            return {"status": "no_board", "message": "No chessboard was found in the captured region.", "timing_ms": int((time.perf_counter() - t0) * 1000)}
        feats = board_features(img, loc)
        bank = self.bank
        warnings: list[str] = []

        occupied = [f for f in feats if f.occupancy >= OCCUPIED and f.shape is not None and f.interior_lum is not None]
        thr, gap = _otsu_split([f.interior_lum for f in occupied]) if occupied else (128.0, 0.0)
        if gap < 25:
            thr = 128.0  # no clear clusters (e.g. one colour only): fall back to mid-grey
            warnings.append("Piece colours are hard to separate.")
        grid: list[list[str | None]] = [[None] * 8 for _ in range(8)]
        info: dict[tuple[int, int], dict] = {}
        for f in feats:
            key = (f.row, f.col)
            if f.occupancy < OCCUPIED or f.shape is None or f.interior_lum is None:
                occ_conf = 1.0 if f.occupancy < OCC_UNSURE_LOW else float(np.clip((OCCUPIED - f.occupancy) / (OCCUPIED - OCC_UNSURE_LOW), 0.3, 1.0))
                info[key] = {"piece": None, "confidence": occ_conf, "probs": None}
                continue
            color = "w" if f.interior_lum > thr else "b"
            color_conf = float(np.clip(abs(f.interior_lum - thr) / max(8.0, gap / 2), 0.0, 1.0)) if gap >= 25 else 0.5
            probs = _softmax(bank.scores(f, color))
            ptype = max(probs, key=probs.get)
            occ_conf = 1.0 if f.occupancy > OCC_UNSURE_HIGH else float(np.clip((f.occupancy - OCCUPIED) / (OCC_UNSURE_HIGH - OCCUPIED), 0.4, 1.0))
            conf = probs[ptype] * (0.6 + 0.4 * color_conf) * occ_conf
            letter = ptype.upper() if color == "w" else ptype
            grid[f.row][f.col] = letter
            info[key] = {"piece": letter, "confidence": conf, "probs": probs, "color": color}

        # Orientation
        if orientation_mode in ("white", "black"):
            flipped, orient_conf, orient_source = orientation_mode == "black", 1.0, "user"
        else:
            flipped, orient_conf = infer_orientation(grid)
            orient_source = "inferred"
            if self.calibrated is not None and orient_conf < 0.3:
                flipped = bool(self.calibrated.meta.get("flipped", flipped))
                orient_source = "calibration_default"
            if orient_conf < 0.3:
                warnings.append("Board orientation is uncertain; please confirm which side is at the bottom.")

        repairs = self._repair(grid, info, flipped)

        board = chess.Board(None)
        for r in range(8):
            for c in range(8):
                if grid[r][c]:
                    board.set_piece_at(_square_for(r, c, flipped), chess.Piece.from_symbol(grid[r][c]))

        turn, turn_source = self._side_to_move(feats, info, flipped, default_turn)
        board.turn = chess.WHITE if turn == "w" else chess.BLACK
        board = infer_castling(board)
        result = validate_fen(board.fen())
        if not result.valid and any(e["code"] == "opposite_check" for e in result.errors) and turn_source != "highlight":
            board.turn = not board.turn
            r2 = validate_fen(board.fen())
            if r2.valid:
                turn = "w" if board.turn == chess.WHITE else "b"
                turn_source = "check_rule"
                result = r2

        sq_confs = [v["confidence"] for v in info.values()]
        occ_confs = [v["confidence"] for v in info.values() if v["piece"]]
        piece_conf = float(np.exp(np.mean(np.log(np.clip(occ_confs, 1e-3, 1))))) if occ_confs else 0.0
        worst = float(min(sq_confs)) if sq_confs else 0.0
        overall = loc.confidence * (0.6 * piece_conf + 0.4 * worst)
        if orientation_mode == "auto":
            overall *= 0.75 + 0.25 * orient_conf
        if repairs:
            overall *= 0.85 ** len(repairs)
        if not result.valid:
            overall *= 0.5
        low = [
            {"square": chess.square_name(_square_for(r, c, flipped)), "piece": v["piece"], "confidence": round(v["confidence"], 3)}
            for (r, c), v in info.items()
            if v["confidence"] < 0.6
        ]
        squares = {
            chess.square_name(_square_for(r, c, flipped)): {"piece": v["piece"], "confidence": round(v["confidence"], 3)}
            for (r, c), v in info.items()
        }
        return {
            "status": "ok" if result.valid else "invalid",
            "fen": result.fen if result.valid else board.fen(),
            "board_fen": board.board_fen(),
            "side_to_move": "white" if turn == "w" else "black",
            "turn_source": turn_source,
            "orientation": "black" if flipped else "white",
            "orientation_confidence": round(orient_conf, 3),
            "orientation_source": orient_source,
            "confidence": round(float(overall), 3),
            "board_confidence": round(loc.confidence, 3),
            "piece_confidence": round(piece_conf, 3),
            "location": loc.to_dict(),
            "low_confidence_squares": low,
            "squares": squares,
            "repairs": repairs,
            "warnings": warnings + [w["message"] for w in result.warnings],
            "validation": result.to_dict(),
            "castling_assumed": board.castling_xfen() if board.castling_rights else "-",
            "templates": bank.kind,
            "timing_ms": int((time.perf_counter() - t0) * 1000),
        }

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _repair(grid, info, flipped: bool) -> list[str]:
        """Enforce one king per side and no pawns on back ranks using 2nd-best types."""
        repairs: list[str] = []

        def alt(key, exclude: set[str]) -> str | None:
            probs = info[key]["probs"]
            if not probs:
                return None
            for t in sorted(probs, key=probs.get, reverse=True):
                if t not in exclude:
                    return t
            return None

        for color in ("w", "b"):
            king = "K" if color == "w" else "k"
            keys = [(r, c) for r in range(8) for c in range(8) if grid[r][c] and info[(r, c)].get("color") == color]
            kings = [k for k in keys if grid[k[0]][k[1]] == king]
            if len(kings) > 1:
                kings.sort(key=lambda k: info[k]["probs"]["k"], reverse=True)
                for k in kings[1:]:
                    t = alt(k, {"k"})
                    if t:
                        new = t.upper() if color == "w" else t
                        repairs.append(f"{chess.square_name(_square_for(*k, flipped))}: {grid[k[0]][k[1]]}->{new} (extra king)")
                        grid[k[0]][k[1]] = new
                        info[k]["piece"] = new
                        info[k]["confidence"] *= 0.7
            elif not kings and keys:
                best = max(keys, key=lambda k: info[k]["probs"]["k"])
                if info[best]["probs"]["k"] > 0.02:
                    repairs.append(f"{chess.square_name(_square_for(*best, flipped))}: {grid[best[0]][best[1]]}->{king} (missing king)")
                    grid[best[0]][best[1]] = king
                    info[best]["piece"] = king
                    info[best]["confidence"] *= 0.6
            for (r, c) in keys:
                if grid[r][c] and grid[r][c].lower() == "p":
                    rank = chess.square_rank(_square_for(r, c, flipped))
                    if rank in (0, 7):
                        t = alt((r, c), {"p", "k"})
                        if t:
                            new = t.upper() if color == "w" else t
                            repairs.append(f"{chess.square_name(_square_for(r, c, flipped))}: pawn on back rank -> {new}")
                            grid[r][c] = new
                            info[(r, c)]["piece"] = new
                            info[(r, c)]["confidence"] *= 0.7
        return repairs

    @staticmethod
    def _side_to_move(feats: list[SquareFeatures], info: dict, flipped: bool, default_turn: str) -> tuple[str, str]:
        """Infer the side to move from last-move highlights when exactly two squares are tinted."""
        light = [f.bg_lab for f in feats if (f.row + f.col) % 2 == 0]
        dark = [f.bg_lab for f in feats if (f.row + f.col) % 2 == 1]
        cl, cd = np.median(light, axis=0), np.median(dark, axis=0)
        sep = float(np.linalg.norm(cl - cd))
        lim = max(8.0, 0.25 * sep)
        tinted = []
        for f in feats:
            base = cl if (f.row + f.col) % 2 == 0 else cd
            if np.linalg.norm(f.bg_lab - base) > lim:
                tinted.append(f)
        if len(tinted) == 2:
            occ = [f for f in tinted if info[(f.row, f.col)]["piece"]]
            if len(occ) == 1:
                moved = info[(occ[0].row, occ[0].col)]["piece"]
                mover = "w" if moved.isupper() else "b"
                return ("b" if mover == "w" else "w"), "highlight"
        return default_turn, "assumed"
