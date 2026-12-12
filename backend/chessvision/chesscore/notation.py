"""Score and move formatting helpers."""

from __future__ import annotations

import math

import chess


def format_eval(cp: int | None, mate: int | None) -> str:
    if mate is not None:
        return f"#{mate}" if mate > 0 else f"-#{abs(mate)}"
    if cp is None:
        return "?"
    return f"{cp / 100:+.2f}"


def win_probability(cp: int | None, mate: int | None) -> float:
    """Win percentage (0..100) for the side the score belongs to (Lichess model)."""
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    if cp is None:
        return 50.0
    cp = max(-1500, min(1500, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def cp_for_graph(cp: int | None, mate: int | None, cap: int = 1000) -> int:
    if mate is not None:
        return cap if mate > 0 else -cap
    if cp is None:
        return 0
    return max(-cap, min(cap, cp))


def san_line(board: chess.Board, moves: list[chess.Move]) -> list[str]:
    b = board.copy(stack=False)
    out = []
    for mv in moves:
        if mv not in b.legal_moves:
            break
        out.append(b.san(mv))
        b.push(mv)
    return out


def numbered_line(board: chess.Board, sans: list[str]) -> str:
    """Render SAN moves with move numbers, e.g. '12. Nf3 Nc6 13. Bb5'."""
    number = board.fullmove_number
    white = board.turn == chess.WHITE
    parts = []
    for i, san in enumerate(sans):
        if white:
            parts.append(f"{number}. {san}")
        else:
            parts.append(f"{number}... {san}" if i == 0 else san)
            number += 1
        white = not white
    return " ".join(parts)
