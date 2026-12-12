"""Move classification rules for game review.

Categories are assigned only from engine evaluations, using win-probability
loss for the moving side (Lichess model, see ``chesscore.notation``):

* blunder      : win% loss >= 30, or a move that allows a forced mate when the
                 mover was not already being mated (the evaluation turns into
                 mate against the mover)
* mistake      : win% loss >= 20
* inaccuracy   : win% loss >= 10
* missed_tactic: an inaccuracy or worse where the engine's best move started a
                 forcing line (mate, or a check/capture line that wins >= 2
                 points of material within 6 plies) worth >= 15 win%
* brilliant    : the engine's top move (loss < 2), that sacrifices >= 2 points
                 of material along the engine line while leaving the mover at
                 >= 50 win%, in a position that was not already decided (< 95%)
* strong       : the engine's top move when the second-best move is >= 15 win%
                 worse (an "only move"), excluding forced replies (two or fewer
                 legal moves) and simple recaptures
* best         : the engine's top move
* excellent    : not the top move, but within 2 win% of it
* good         : win% loss below the inaccuracy threshold
* book         : still inside the opening database
"""

from __future__ import annotations

import math

BLUNDER = 30.0
MISTAKE = 20.0
INACCURACY = 10.0
ONLY_MOVE_GAP = 15.0
MISSED_TACTIC_GAIN = 15.0

NEGATIVE = ("blunder", "mistake", "inaccuracy")
CATEGORY_ORDER = ["brilliant", "strong", "best", "excellent", "good", "book", "inaccuracy", "mistake", "blunder", "missed_tactic"]


def move_accuracy(win_loss: float) -> float:
    """Lichess-style accuracy for a single move from its win% loss."""
    acc = 103.1668 * math.exp(-0.04354 * max(0.0, win_loss)) - 3.1669
    return max(0.0, min(100.0, acc))


def game_accuracy(white_wins: list[float], first_mover_white: bool = True) -> dict:
    """Game accuracy per side, Lichess method.

    ``white_wins`` holds White's win% for the start position and after every
    move. Each move's accuracy is weighted by the volatility (standard
    deviation of win%) of the surrounding window, and the weighted mean is
    averaged with the harmonic mean so a few large errors count.
    """
    n_moves = len(white_wins) - 1
    out: dict = {"white": None, "black": None}
    if n_moves <= 0:
        return out
    size = max(2, min(8, n_moves // 10))
    windows = []
    if len(white_wins) >= size:
        first = white_wins[:size]
        windows = [first] * max(0, size - 2) + [white_wins[i:i + size] for i in range(len(white_wins) - size + 1)]
    else:
        windows = [white_wins] * n_moves

    def stdev(xs: list[float]) -> float:
        m = sum(xs) / len(xs)
        return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))

    weights = [max(0.5, min(12.0, stdev(w))) for w in windows][:n_moves]
    while len(weights) < n_moves:
        weights.append(weights[-1] if weights else 1.0)
    per: dict[str, list[tuple[float, float]]] = {"white": [], "black": []}
    for i in range(n_moves):
        white_moves = (i % 2 == 0) == first_mover_white
        before, after = white_wins[i], white_wins[i + 1]
        if not white_moves:
            before, after = 100 - before, 100 - after
        acc = move_accuracy(max(0.0, before - after))
        per["white" if white_moves else "black"].append((acc, weights[i]))
    for side, items in per.items():
        if not items:
            continue
        wsum = sum(w for _, w in items)
        weighted = sum(a * w for a, w in items) / wsum
        harmonic = len(items) / sum(1.0 / max(a, 0.1) for a, _ in items)
        out[side] = round((weighted + harmonic) / 2, 1)
    return out


def classify(
    *,
    win_loss: float,
    played_is_best: bool,
    second_best_gap: float | None,
    sacrifice_points: int,
    win_after_for_mover: float,
    win_before_for_mover: float,
    in_book: bool,
    best_is_forcing_tactic: bool,
    best_vs_played_gap: float,
    allows_mate: bool = False,
    trivial: bool = False,
) -> tuple[str, bool]:
    """Return (category, missed_tactic_flag)."""
    if in_book:
        return "book", False
    if win_loss >= BLUNDER or allows_mate:
        cat = "blunder"
    elif win_loss >= MISTAKE:
        cat = "mistake"
    elif win_loss >= INACCURACY:
        cat = "inaccuracy"
    else:
        cat = None
    if cat is not None:
        missed = best_is_forcing_tactic and best_vs_played_gap >= MISSED_TACTIC_GAIN
        return cat, missed
    if played_is_best or win_loss < 2.0:
        if (
            played_is_best
            and sacrifice_points >= 2
            and win_after_for_mover >= 50.0
            and win_before_for_mover < 95.0
        ):
            return "brilliant", False
        if played_is_best and not trivial and second_best_gap is not None and second_best_gap >= ONLY_MOVE_GAP:
            return "strong", False
        return ("best" if played_is_best else "excellent"), False
    return "good", False
