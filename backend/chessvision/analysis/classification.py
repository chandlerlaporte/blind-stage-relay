"""Move classification rules for game review.

Categories are assigned only from engine evaluations, using win-probability
loss for the moving side (Lichess model, see ``chesscore.notation``):

* blunder      : win% loss >= 30
* mistake      : win% loss >= 20
* inaccuracy   : win% loss >= 10
* missed_tactic: an inaccuracy or worse where the engine's best move started a
                 forcing line (mate, or a check/capture line that wins >= 2
                 points of material within 6 plies) worth >= 15 win%
* brilliant    : the engine's top move (loss < 2), that sacrifices >= 2 points
                 of material along the engine line while leaving the mover at
                 >= 50 win%, in a position that was not already decided (< 95%)
* strong       : the engine's top move when the second-best move is >= 10 win%
                 worse (an "only move")
* best / good / book : everything else (book = still inside the opening database)
"""

from __future__ import annotations

import math

BLUNDER = 30.0
MISTAKE = 20.0
INACCURACY = 10.0
ONLY_MOVE_GAP = 10.0
MISSED_TACTIC_GAIN = 15.0

NEGATIVE = ("blunder", "mistake", "inaccuracy")
CATEGORY_ORDER = ["brilliant", "strong", "best", "good", "book", "inaccuracy", "mistake", "blunder", "missed_tactic"]


def move_accuracy(win_loss: float) -> float:
    """Lichess-style accuracy for a single move from its win% loss."""
    acc = 103.1668 * math.exp(-0.04354 * max(0.0, win_loss)) - 3.1669
    return max(0.0, min(100.0, acc))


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
) -> tuple[str, bool]:
    """Return (category, missed_tactic_flag)."""
    if in_book:
        return "book", False
    if win_loss >= BLUNDER:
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
        if played_is_best and second_best_gap is not None and second_best_gap >= ONLY_MOVE_GAP:
            return "strong", False
        return ("best" if played_is_best else "good"), False
    return "good", False
