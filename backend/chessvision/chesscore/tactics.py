"""Deterministic tactical motif detection.

Every motif reported here is computed from the board, never guessed: hanging
pieces, pins, skewers, and the checks/captures/forks/discovered attacks that
occur along an engine principal variation. These facts are what Claude is
allowed to explain.
"""

from __future__ import annotations

import chess

from .features import PIECE_NAMES, PIECE_VALUES
from .position import side_name

_SLIDER_DIRS = {
    chess.BISHOP: [(1, 1), (1, -1), (-1, 1), (-1, -1)],
    chess.ROOK: [(1, 0), (-1, 0), (0, 1), (0, -1)],
}
_SLIDER_DIRS[chess.QUEEN] = _SLIDER_DIRS[chess.BISHOP] + _SLIDER_DIRS[chess.ROOK]


def _value(pt: int | None) -> int:
    if pt == chess.KING:
        return 100
    return PIECE_VALUES.get(pt or 0, 0)


def _desc(board: chess.Board, sq: int) -> str:
    p = board.piece_at(sq)
    if p is None:
        return chess.square_name(sq)
    return f"{side_name(p.color)} {PIECE_NAMES[p.piece_type]} on {chess.square_name(sq)}"


def hanging_pieces(board: chess.Board, color: chess.Color) -> list[dict]:
    """Pieces of ``color`` attacked and either undefended or attacked by a cheaper piece."""
    out = []
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        defenders = board.attackers(color, sq)
        cheapest = min(_value(board.piece_type_at(a)) for a in attackers)
        val = _value(piece.piece_type)
        reason = None
        if not defenders:
            reason = "undefended"
        elif cheapest < val:
            reason = "attacked_by_lower_value_piece"
        if reason:
            out.append(
                {
                    "square": chess.square_name(sq),
                    "piece": PIECE_NAMES[piece.piece_type],
                    "color": side_name(color),
                    "reason": reason,
                    "attackers": sorted(chess.square_name(a) for a in attackers),
                    "defenders": sorted(chess.square_name(d) for d in defenders),
                }
            )
    return out


def pins_and_skewers(board: chess.Board) -> dict:
    """Scan every enemy slider ray for two pieces of the same colour in a row."""
    pins, skewers = [], []
    for sq, piece in board.piece_map().items():
        if piece.piece_type not in _SLIDER_DIRS:
            continue
        for df, dr in _SLIDER_DIRS[piece.piece_type]:
            f, r = chess.square_file(sq), chess.square_rank(sq)
            hit: list[int] = []
            while True:
                f += df
                r += dr
                if not (0 <= f <= 7 and 0 <= r <= 7):
                    break
                s = chess.square(f, r)
                p = board.piece_at(s)
                if p is None:
                    continue
                if p.color == piece.color:
                    break
                hit.append(s)
                if len(hit) == 2:
                    break
            if len(hit) != 2:
                continue
            front, back = hit
            fv, bv = _value(board.piece_type_at(front)), _value(board.piece_type_at(back))
            item = {
                "attacker": _desc(board, sq),
                "front": _desc(board, front),
                "behind": _desc(board, back),
            }
            if board.piece_type_at(back) == chess.KING:
                item["kind"] = "absolute_pin"
                pins.append(item)
            elif bv > fv:
                item["kind"] = "relative_pin"
                pins.append(item)
            elif fv > bv and board.piece_type_at(front) != chess.PAWN:
                item["kind"] = "skewer" if board.piece_type_at(front) == chess.KING or fv >= 5 else "x_ray"
                skewers.append(item)
    return {"pins": pins, "skewers": skewers}


def _attacked_targets(board: chess.Board, sq: int) -> list[int]:
    p = board.piece_at(sq)
    if p is None:
        return []
    return [t for t in board.attacks(sq) if board.piece_at(t) is not None and board.piece_at(t).color != p.color]


def move_motifs(board: chess.Board, move: chess.Move) -> list[dict]:
    """Motifs created by playing ``move`` in ``board`` (board is not modified)."""
    motifs: list[dict] = []
    mover = board.turn
    moved_type = board.piece_type_at(move.from_square)
    san = board.san(move)
    if board.is_capture(move):
        captured = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        motifs.append({"type": "capture", "san": san, "captured": PIECE_NAMES.get(captured, "piece")})
    if move.promotion:
        motifs.append({"type": "promotion", "san": san, "piece": PIECE_NAMES[move.promotion]})

    before_attacks: dict[int, set[int]] = {
        s: set(_attacked_targets(board, s)) for s, p in board.piece_map().items() if p.color == mover
    }
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        motifs.append({"type": "checkmate", "san": san})
    elif after.is_check():
        checkers = list(after.checkers())
        if any(c != move.to_square for c in checkers):
            motifs.append({"type": "discovered_check" if move.to_square not in checkers else "double_check", "san": san})
        else:
            motifs.append({"type": "check", "san": san})

    # Fork: the moved piece attacks two or more valuable or undefended enemy pieces.
    targets = _attacked_targets(after, move.to_square)
    mover_val = _value(after.piece_type_at(move.to_square))
    worthy = []
    for t in targets:
        tv = _value(after.piece_type_at(t))
        undefended = not after.attackers(not mover, t)
        if after.piece_type_at(t) == chess.KING or tv > mover_val or (undefended and tv >= 3):
            worthy.append(t)
    if len(worthy) >= 2:
        motifs.append(
            {
                "type": "fork",
                "san": san,
                "piece": PIECE_NAMES.get(moved_type, "piece"),
                "targets": [_desc(after, t) for t in worthy],
            }
        )

    # Discovered attack: another friendly piece now attacks a new valuable target.
    for s, p in after.piece_map().items():
        if p.color != mover or s == move.to_square:
            continue
        new = set(_attacked_targets(after, s)) - before_attacks.get(s, set())
        valuable = [t for t in new if _value(after.piece_type_at(t)) >= 3]
        if valuable and p.piece_type in _SLIDER_DIRS:
            motifs.append(
                {
                    "type": "discovered_attack",
                    "san": san,
                    "by": _desc(after, s),
                    "targets": [_desc(after, t) for t in valuable],
                }
            )
            break

    # Hanging piece created for the mover (the moved piece is now en prise).
    to_attackers = after.attackers(not mover, move.to_square)
    if to_attackers and moved_type != chess.KING:
        defenders = after.attackers(mover, move.to_square)
        cheapest = min(_value(after.piece_type_at(a)) for a in to_attackers)
        if not defenders or cheapest < _value(moved_type):
            motifs.append({"type": "piece_left_en_prise", "san": san, "square": chess.square_name(move.to_square)})
    return motifs


def material_points(board: chess.Board, color: chess.Color) -> int:
    return sum(_value(pt) * len(board.pieces(pt, color)) for pt in (1, 2, 3, 4, 5))


def line_motifs(board: chess.Board, moves: list[chess.Move], max_plies: int = 8) -> dict:
    """Walk a principal variation and record motifs ply by ply plus the material swing."""
    b = board.copy(stack=False)
    root = board.turn
    start = material_points(b, root) - material_points(b, not root)
    plies = []
    for i, mv in enumerate(moves[:max_plies]):
        if mv not in b.legal_moves:
            break
        motifs = move_motifs(b, mv)
        plies.append({"ply": i + 1, "side": side_name(b.turn), "san": b.san(mv), "motifs": motifs})
        b.push(mv)
    end = material_points(b, root) - material_points(b, not root)
    return {"plies": plies, "material_swing_for_side_to_move": end - start, "final_fen": b.fen()}


def tactical_report(board: chess.Board) -> dict:
    ps = pins_and_skewers(board)
    checks = []
    captures = []
    for mv in board.legal_moves:
        if board.gives_check(mv):
            checks.append(board.san(mv))
        if board.is_capture(mv):
            captures.append(board.san(mv))
    return {
        "hanging": {
            "white": hanging_pieces(board, chess.WHITE),
            "black": hanging_pieces(board, chess.BLACK),
        },
        "pins": ps["pins"],
        "skewers": ps["skewers"],
        "checks_available": sorted(checks),
        "captures_available": sorted(captures),
        "in_check": board.is_check(),
    }
