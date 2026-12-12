"""Static, rule-based position features.

These are deterministic measurements of the board (counts of pawns, attacks,
mobility, ...). They are descriptive aids for the breakdown tab and factual
inputs for Claude; Stockfish remains the source of truth for evaluation.
"""

from __future__ import annotations

import chess

from .position import side_name

PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}
CORE_CENTER = [chess.D4, chess.E4, chess.D5, chess.E5]
EXTENDED_CENTER = [
    sq
    for sq in chess.SQUARES
    if 2 <= chess.square_file(sq) <= 5 and 2 <= chess.square_rank(sq) <= 5 and sq not in CORE_CENTER
]


def _clamp(v: float, lo: float = 0, hi: float = 100) -> int:
    return int(round(max(lo, min(hi, v))))


# ---------------------------------------------------------------------------- material
def material(board: chess.Board) -> dict:
    counts = {}
    points = {}
    for color in (chess.WHITE, chess.BLACK):
        c = {PIECE_NAMES[pt]: len(board.pieces(pt, color)) for pt in PIECE_VALUES if pt != chess.KING}
        counts[side_name(color)] = c
        points[side_name(color)] = sum(PIECE_VALUES[pt] * len(board.pieces(pt, color)) for pt in PIECE_VALUES)
    diff = points["white"] - points["black"]
    bishop_pair = {
        side_name(c): len(board.pieces(chess.BISHOP, c)) >= 2 for c in (chess.WHITE, chess.BLACK)
    }
    notes = []
    w, b = counts["white"], counts["black"]
    if w["queen"] != b["queen"]:
        notes.append(f"Queen imbalance: White {w['queen']} vs Black {b['queen']}.")
    w_minor, b_minor = w["knight"] + w["bishop"], b["knight"] + b["bishop"]
    if w["rook"] != b["rook"] and w_minor != b_minor:
        notes.append("Exchange-type imbalance between rooks and minor pieces.")
    if bishop_pair["white"] and not bishop_pair["black"]:
        notes.append("White holds the bishop pair.")
    if bishop_pair["black"] and not bishop_pair["white"]:
        notes.append("Black holds the bishop pair.")
    if diff == 0 and not notes:
        notes.append("Material is level.")
    elif diff:
        leader = "White" if diff > 0 else "Black"
        notes.append(f"{leader} is ahead by {abs(diff)} point{'s' if abs(diff) != 1 else ''} of material.")
    return {
        "counts": counts,
        "points": points,
        "balance": diff,
        "bishop_pair": bishop_pair,
        "phase": game_phase(board),
        "notes": notes,
    }


def game_phase(board: chess.Board) -> str:
    non_pawn = sum(
        PIECE_VALUES[pt] * len(board.pieces(pt, c))
        for c in (chess.WHITE, chess.BLACK)
        for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    )
    if board.fullmove_number <= 10 and non_pawn >= 56:
        return "opening"
    if non_pawn <= 26:
        return "endgame"
    return "middlegame"


# ----------------------------------------------------------------------------- king safety
def _king_zone(king_sq: int, color: chess.Color) -> list[int]:
    zone = set(chess.SquareSet(chess.BB_KING_ATTACKS[king_sq]))
    zone.add(king_sq)
    # include two squares further forward of the king
    f, r = chess.square_file(king_sq), chess.square_rank(king_sq)
    fwd = 2 if color == chess.WHITE else -2
    for df in (-1, 0, 1):
        ff, rr = f + df, r + fwd
        if 0 <= ff <= 7 and 0 <= rr <= 7:
            zone.add(chess.square(ff, rr))
    return sorted(zone)


def king_safety(board: chess.Board, color: chess.Color) -> dict:
    ksq = board.king(color)
    if ksq is None:
        return {"score": 0, "notes": ["No king on the board."]}
    enemy = not color
    f, r = chess.square_file(ksq), chess.square_rank(ksq)
    direction = 1 if color == chess.WHITE else -1

    shield = 0
    for df in (-1, 0, 1):
        ff = f + df
        if not 0 <= ff <= 7:
            continue
        for dr in (1, 2):
            rr = r + direction * dr
            if 0 <= rr <= 7 and board.piece_at(chess.square(ff, rr)) == chess.Piece(chess.PAWN, color):
                shield += 1
                break

    open_files, semi_open = [], []
    for df in (-1, 0, 1):
        ff = f + df
        if not 0 <= ff <= 7:
            continue
        file_bb = chess.BB_FILES[ff]
        own = board.pieces_mask(chess.PAWN, color) & file_bb
        theirs = board.pieces_mask(chess.PAWN, enemy) & file_bb
        if not own and not theirs:
            open_files.append(chess.FILE_NAMES[ff])
        elif not own:
            semi_open.append(chess.FILE_NAMES[ff])

    zone = _king_zone(ksq, color)
    attackers: set[int] = set()
    attacked_squares = 0
    attack_weight = 0
    weights = {chess.PAWN: 1, chess.KNIGHT: 2, chess.BISHOP: 2, chess.ROOK: 3, chess.QUEEN: 5, chess.KING: 0}
    for sq in zone:
        atk = board.attackers(enemy, sq)
        if atk:
            attacked_squares += 1
        for a in atk:
            if a not in attackers:
                attackers.add(a)
                pt = board.piece_type_at(a)
                attack_weight += weights.get(pt, 0)

    back_rank = chess.BB_RANK_1 if color == chess.WHITE else chess.BB_RANK_8
    castled = (ksq in (chess.G1, chess.C1, chess.B1) and color == chess.WHITE) or (
        ksq in (chess.G8, chess.C8, chess.B8) and color == chess.BLACK
    )
    can_castle = board.has_castling_rights(color)
    enemy_queen = bool(board.pieces(chess.QUEEN, enemy))
    phase = game_phase(board)

    score = 100.0
    if phase != "endgame":
        score -= (3 - shield) * 10
        score -= len(open_files) * 12 + len(semi_open) * 6
        if not castled and not can_castle and (1 << ksq) & back_rank == 0:
            score -= 10
        if not castled and not can_castle and phase == "middlegame":
            score -= 8
    score -= attack_weight * (4 if enemy_queen else 2)
    if board.turn == color and board.is_check():
        score -= 15
    notes = []
    if phase != "endgame":
        notes.append(f"{shield}/3 pawn-shield squares occupied.")
    if open_files:
        notes.append(f"Open file(s) near the king: {', '.join(open_files)}.")
    if semi_open:
        notes.append(f"Half-open file(s) near the king: {', '.join(semi_open)}.")
    if attackers:
        notes.append(f"{len(attackers)} enemy piece(s) bear on the king zone.")
    if castled:
        notes.append("King has castled.")
    elif can_castle:
        notes.append("King can still castle.")
    return {
        "score": _clamp(score),
        "king_square": chess.square_name(ksq),
        "pawn_shield": shield,
        "open_files": open_files,
        "semi_open_files": semi_open,
        "zone_attackers": len(attackers),
        "attacked_zone_squares": attacked_squares,
        "castled": castled,
        "can_castle": can_castle,
        "in_check": board.is_check() and board.turn == color,
        "notes": notes,
    }


# ---------------------------------------------------------------------------- activity
def _mobility(board: chess.Board, color: chess.Color) -> tuple[int, dict]:
    b = board.copy(stack=False)
    b.turn = color
    b.ep_square = None
    per_type: dict[str, int] = {}
    total = 0
    for move in b.pseudo_legal_moves:
        pt = b.piece_type_at(move.from_square)
        if pt in (chess.PAWN, chess.KING):
            continue
        # do not count moves onto squares occupied by own pieces (pseudo_legal excludes these already)
        total += 1
        per_type[PIECE_NAMES[pt]] = per_type.get(PIECE_NAMES[pt], 0) + 1
    return total, per_type


def piece_activity(board: chess.Board) -> dict:
    result = {}
    mob = {}
    for color in (chess.WHITE, chess.BLACK):
        total, per_type = _mobility(board, color)
        mob[color] = total
        undeveloped = 0
        home = chess.BB_RANK_1 if color == chess.WHITE else chess.BB_RANK_8
        for pt in (chess.KNIGHT, chess.BISHOP):
            undeveloped += len(board.pieces(pt, color) & chess.SquareSet(home))
        rooks_open = []
        for sq in board.pieces(chess.ROOK, color):
            file_bb = chess.BB_FILES[chess.square_file(sq)]
            if not board.pieces_mask(chess.PAWN, color) & file_bb:
                rooks_open.append(chess.square_name(sq))
        seventh = chess.BB_RANK_7 if color == chess.WHITE else chess.BB_RANK_2
        rooks_seventh = [chess.square_name(s) for s in board.pieces(chess.ROOK, color) if (1 << s) & seventh]
        outposts = []
        for sq in board.pieces(chess.KNIGHT, color):
            rank = chess.square_rank(sq) if color == chess.WHITE else 7 - chess.square_rank(sq)
            if rank >= 4 and board.attackers(color, sq) & board.pieces(chess.PAWN, color):
                f = chess.square_file(sq)
                enemy_pawns_can_hit = False
                for ef in (f - 1, f + 1):
                    if 0 <= ef <= 7:
                        for ep in board.pieces(chess.PAWN, not color):
                            if chess.square_file(ep) == ef:
                                er = chess.square_rank(ep)
                                if (color == chess.WHITE and er > chess.square_rank(sq)) or (
                                    color == chess.BLACK and er < chess.square_rank(sq)
                                ):
                                    enemy_pawns_can_hit = True
                if not enemy_pawns_can_hit:
                    outposts.append(chess.square_name(sq))
        result[side_name(color)] = {
            "mobility": total,
            "mobility_by_piece": per_type,
            "undeveloped_minor_pieces": undeveloped,
            "rooks_on_open_or_half_open_files": rooks_open,
            "rooks_on_seventh": rooks_seventh,
            "knight_outposts": outposts,
        }
    total = mob[chess.WHITE] + mob[chess.BLACK]
    w_share = 50 if total == 0 else 100 * mob[chess.WHITE] / total
    for color, share in ((chess.WHITE, w_share), (chess.BLACK, 100 - w_share)):
        r = result[side_name(color)]
        bonus = 3 * len(r["rooks_on_open_or_half_open_files"]) + 4 * len(r["rooks_on_seventh"]) + 4 * len(
            r["knight_outposts"]
        )
        penalty = 4 * r["undeveloped_minor_pieces"] if game_phase(board) != "endgame" else 0
        r["score"] = _clamp(share + bonus - penalty)
    notes = []
    if abs(w_share - 50) >= 8:
        leader = "White" if w_share > 50 else "Black"
        notes.append(f"{leader}'s pieces are more mobile ({mob[chess.WHITE]} vs {mob[chess.BLACK]} moves).")
    else:
        notes.append(f"Piece mobility is roughly equal ({mob[chess.WHITE]} vs {mob[chess.BLACK]} moves).")
    result["notes"] = notes
    return result


# ------------------------------------------------------------------------- pawn structure
def pawn_structure(board: chess.Board) -> dict:
    out: dict = {}
    for color in (chess.WHITE, chess.BLACK):
        pawns = board.pieces(chess.PAWN, color)
        enemy_pawns = board.pieces(chess.PAWN, not color)
        files = [chess.square_file(s) for s in pawns]
        file_counts = {f: files.count(f) for f in set(files)}
        doubled = sorted(chess.FILE_NAMES[f] for f, n in file_counts.items() if n > 1)
        isolated, passed, backward = [], [], []
        for sq in pawns:
            f, r = chess.square_file(sq), chess.square_rank(sq)
            if (f - 1) not in file_counts and (f + 1) not in file_counts:
                isolated.append(chess.square_name(sq))
            # passed: no enemy pawns ahead on same or adjacent files
            is_passed = True
            for ep in enemy_pawns:
                ef, er = chess.square_file(ep), chess.square_rank(ep)
                if abs(ef - f) <= 1 and ((color == chess.WHITE and er > r) or (color == chess.BLACK and er < r)):
                    is_passed = False
                    break
            if is_passed:
                passed.append(chess.square_name(sq))
            # backward (simplified): no friendly pawn on adjacent files level or behind, and the
            # square in front is attacked by an enemy pawn.
            support = False
            for fp in pawns:
                ff, fr = chess.square_file(fp), chess.square_rank(fp)
                if abs(ff - f) == 1 and ((color == chess.WHITE and fr <= r) or (color == chess.BLACK and fr >= r)):
                    support = True
            front = sq + (8 if color == chess.WHITE else -8)
            if 0 <= front < 64 and not support and sq not in isolated:
                if board.attackers(not color, front) & enemy_pawns:
                    backward.append(chess.square_name(sq))
        islands = 0
        prev = False
        for f in range(8):
            has = f in file_counts
            if has and not prev:
                islands += 1
            prev = has
        score = 100 - 8 * len(doubled) - 7 * len(isolated) - 5 * len(backward) - 4 * max(0, islands - 1)
        score += 8 * len(passed)
        out[side_name(color)] = {
            "pawns": len(pawns),
            "doubled_files": doubled,
            "isolated": sorted(isolated),
            "backward": sorted(backward),
            "passed": sorted(passed),
            "islands": islands,
            "score": _clamp(score),
        }
    notes = []
    for side in ("white", "black"):
        s = out[side]
        bits = []
        if s["passed"]:
            bits.append(f"passed pawn(s) on {', '.join(s['passed'])}")
        if s["isolated"]:
            bits.append(f"isolated pawn(s) on {', '.join(s['isolated'])}")
        if s["doubled_files"]:
            bits.append(f"doubled pawns on the {', '.join(s['doubled_files'])}-file")
        if bits:
            notes.append(f"{side.capitalize()}: " + "; ".join(bits) + ".")
    if not notes:
        notes.append("Neither side has obvious pawn weaknesses.")
    out["notes"] = notes
    return out


# -------------------------------------------------------------------------- center control
def center_control(board: chess.Board) -> dict:
    out = {}
    raw = {}
    for color in (chess.WHITE, chess.BLACK):
        core_attacks = sum(len(board.attackers(color, sq)) for sq in CORE_CENTER)
        ext_attacks = sum(len(board.attackers(color, sq)) for sq in EXTENDED_CENTER)
        occupied = [
            chess.square_name(sq)
            for sq in CORE_CENTER
            if board.piece_at(sq) is not None and board.piece_at(sq).color == color
        ]
        pawn_center = [
            chess.square_name(sq) for sq in CORE_CENTER if board.piece_at(sq) == chess.Piece(chess.PAWN, color)
        ]
        value = 2 * core_attacks + ext_attacks + 3 * len(occupied) + 2 * len(pawn_center)
        raw[color] = value
        out[side_name(color)] = {
            "core_attacks": core_attacks,
            "extended_attacks": ext_attacks,
            "occupied_center": occupied,
            "pawn_center": pawn_center,
        }
    total = raw[chess.WHITE] + raw[chess.BLACK]
    w = 50 if total == 0 else 100 * raw[chess.WHITE] / total
    out["white"]["score"] = _clamp(w)
    out["black"]["score"] = _clamp(100 - w)
    leader = "White" if w > 55 else "Black" if w < 45 else None
    out["notes"] = [f"{leader} controls more of the center." if leader else "Central control is balanced."]
    return out


def space(board: chess.Board) -> dict:
    """Squares in the opponent's half attacked by pawns or occupied, a coarse space count."""
    res = {}
    for color in (chess.WHITE, chess.BLACK):
        ranks = range(4, 8) if color == chess.WHITE else range(0, 4)
        n = 0
        for r in ranks:
            for f in range(8):
                sq = chess.square(f, r)
                if board.attackers(color, sq):
                    n += 1
        res[side_name(color)] = n
    return res


def position_breakdown(board: chess.Board) -> dict:
    return {
        "material": material(board),
        "king_safety": {
            "white": king_safety(board, chess.WHITE),
            "black": king_safety(board, chess.BLACK),
        },
        "piece_activity": piece_activity(board),
        "pawn_structure": pawn_structure(board),
        "center_control": center_control(board),
        "space": space(board),
        "phase": game_phase(board),
    }
