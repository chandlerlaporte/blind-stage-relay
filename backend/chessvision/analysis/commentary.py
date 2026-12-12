"""Per-move coach comments for game review, built only from engine output and the board.

Every sentence here states something that was computed: the engine's best move
and its line, the opponent's best reply, material that changes hands along an
engine line, motifs detected on the board (forks, checks, pieces left en
prise), mates reported by the engine, and pawn-structure or castling changes.
Nothing is invented: when there is no concrete fact to report, the comment says
so in general terms (for example "no immediate tactic").
"""

from __future__ import annotations

import chess

from ..chesscore.features import PIECE_NAMES, king_safety, pawn_structure
from ..chesscore.notation import numbered_line
from ..chesscore.position import side_name
from ..chesscore.tactics import material_points, move_motifs

LABELS = {
    "brilliant": "a brilliant move",
    "strong": "a great move",
    "best": "the best move",
    "excellent": "an excellent move",
    "good": "a good move",
    "book": "a book move",
    "inaccuracy": "an inaccuracy",
    "mistake": "a mistake",
    "blunder": "a blunder",
}
NEGATIVE = ("inaccuracy", "mistake", "blunder")
_COUNT_WORDS = {1: "a", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
_ORDER = (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)


# ---------------------------------------------------------------------- helpers
def _name(color: chess.Color) -> str:
    return side_name(color).capitalize()


def assess(white_text: str | None) -> str:
    """Plain-language reading of a White-point-of-view evaluation string."""
    t = (white_text or "").strip()
    if t.startswith("#") or t.startswith("+#") or t.startswith("+M") or t.startswith("M"):
        return "a forced mate for White"
    if t.startswith("-#") or t.startswith("-M"):
        return "a forced mate for Black"
    try:
        v = float(t.replace("+", ""))
    except ValueError:
        return "an unclear position"
    a = abs(v)
    side = "White" if v > 0 else "Black"
    if a < 0.3:
        return "a roughly equal position"
    if a < 1.0:
        return f"a slight edge for {side}"
    if a < 2.5:
        return f"a clear advantage for {side}"
    return f"a winning position for {side}"


def _counts(board: chess.Board, color: chess.Color) -> dict[int, int]:
    return {pt: len(board.pieces(pt, color)) for pt in _ORDER}


def _pieces_phrase(counts: dict[int, int]) -> str:
    parts = []
    for pt in _ORDER:
        n = counts.get(pt, 0)
        if n <= 0:
            continue
        word = PIECE_NAMES[pt] + ("s" if n > 1 else "")
        article = _COUNT_WORDS.get(n, str(n))
        if pt == chess.QUEEN and n == 1:
            article = "the"
        parts.append(f"{article} {word}")
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def material_change(start: chess.Board, end: chess.Board, side: chess.Color) -> dict:
    """What ``side`` won and lost between two positions (promotions counted as gains)."""
    s_own, e_own = _counts(start, side), _counts(end, side)
    s_opp, e_opp = _counts(start, not side), _counts(end, not side)
    won = {pt: max(0, s_opp[pt] - e_opp[pt]) for pt in _ORDER}
    lost = {pt: max(0, s_own[pt] - e_own[pt]) for pt in _ORDER}
    # A promotion turns a lost pawn into a new piece: do not report the pawn as lost.
    for pt in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
        gained = max(0, e_own[pt] - s_own[pt])
        if gained:
            lost[chess.PAWN] = max(0, lost[chess.PAWN] - gained)
    net = (material_points(end, side) - material_points(end, not side)) - (
        material_points(start, side) - material_points(start, not side)
    )
    return {"won": won, "lost": lost, "net": net}


def trade_phrase(change: dict) -> str | None:
    """'wins a knight', 'wins the exchange', 'wins a rook for a bishop'; None when nothing is won."""
    if change["net"] <= 0:
        return None
    won, lost = change["won"], change["lost"]
    w_total, l_total = sum(won.values()), sum(lost.values())
    if w_total == 0:
        return None
    # Cancel out like-for-like trades so 'a knight for a knight' is not reported.
    w, l_ = dict(won), dict(lost)
    for pt in _ORDER:
        k = min(w[pt], l_[pt])
        w[pt] -= k
        l_[pt] -= k
    # Knights and bishops are worth the same: a knight for a bishop is an even trade.
    for a, b in ((chess.KNIGHT, chess.BISHOP), (chess.BISHOP, chess.KNIGHT)):
        k = min(w[a], l_[b])
        w[a] -= k
        l_[b] -= k
    if sum(w.values()) == 0:
        return None
    if w[chess.ROOK] == 1 and sum(w.values()) == 1 and l_[chess.ROOK] == 0 and (l_[chess.KNIGHT] + l_[chess.BISHOP]) == 1 and sum(l_.values()) == 1:
        return "wins the exchange"
    if l_total == 0 or sum(l_.values()) == 0:
        return f"wins {_pieces_phrase(w)}"
    return f"wins {_pieces_phrase(w)} for {_pieces_phrase(l_)}"


def _play(board: chess.Board, ucis: list[str], max_plies: int) -> tuple[chess.Board, list[str]]:
    b = board.copy(stack=False)
    sans: list[str] = []
    for u in ucis[:max_plies]:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            break
        if mv not in b.legal_moves:
            break
        sans.append(b.san(mv))
        b.push(mv)
    return b, sans


def _line_text(board: chess.Board, sans: list[str]) -> str:
    return numbered_line(board, sans)


def settled_line(board: chess.Board, pv_uci: list[str], max_plies: int = 6) -> tuple[chess.Board, list[str], bool]:
    """Follow an engine line, stopping where the material has settled.

    The line is cut after the longest prefix (up to ``max_plies``) whose next
    move is not a capture, so a count never stops in the middle of an exchange.
    Returns (end board, SAN moves, mated) where ``mated`` means the line ends in mate.
    """
    b = board.copy(stack=False)
    boards: list[chess.Board] = [b.copy(stack=False)]
    sans: list[str] = []
    moves: list[chess.Move] = []
    for u in pv_uci:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            break
        if mv not in b.legal_moves:
            break
        moves.append(mv)
        sans.append(b.san(mv))
        b.push(mv)
        boards.append(b.copy(stack=False))
        if b.is_checkmate():
            break
    if boards[-1].is_checkmate():
        return boards[-1], sans, True
    best = 0
    for i in range(1, min(max_plies, len(moves)) + 1):
        nxt = moves[i] if i < len(moves) else None
        if (nxt is None or not boards[i].is_capture(nxt)) and not boards[i].is_check():
            best = i
    return boards[best], sans[:best], False


def _tactic_after(board: chess.Board, pv_uci: list[str], side: chess.Color, plies: int = 6, baseline: chess.Board | None = None) -> dict:
    """Material result for ``side`` of following an engine line from ``board``.

    ``baseline`` is the position material is counted from (defaults to ``board``);
    passing the position before the opponent's last move stops a recapture from
    being reported as winning material.
    """
    end, sans, mated = settled_line(board, pv_uci, plies)
    if mated:
        return {"end": end, "sans": sans, "change": None, "phrase": None, "mated": True}
    change = material_change(baseline or board, end, side)
    if baseline is not None:
        direct = material_change(board, end, side)
        if direct["net"] <= 0:
            change = {**change, "net": 0}
    return {"end": end, "sans": sans, "change": change, "phrase": trade_phrase(change), "mated": False}


def _motif_phrase(board: chess.Board, move: chess.Move) -> str | None:
    """A factual verb phrase about what a move does on the board ('forks the ...'), or None."""
    motifs = move_motifs(board, move)
    types = {m["type"]: m for m in motifs}
    if "checkmate" in types:
        return "delivers checkmate"
    if "fork" in types:
        return f"forks the {_join([_strip_color(t) for t in types['fork']['targets']])}"
    if "double_check" in types:
        return "gives double check"
    if "discovered_check" in types:
        return "uncovers a discovered check"
    if "discovered_attack" in types:
        return f"opens a discovered attack on the {_join([_strip_color(t) for t in types['discovered_attack']['targets']])}"
    if "promotion" in types:
        return f"promotes to a {types['promotion']['piece']}"
    return None


def _strip_color(desc: str) -> str:
    # 'Black rook on a8' -> 'rook on a8'
    parts = desc.split(" ", 1)
    return parts[1] if len(parts) == 2 and parts[0].lower() in ("white", "black") else desc


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def character_notes(board: chess.Board, move: chess.Move) -> list[str]:
    """Plain facts about the type of move (development, castling, centre, open file)."""
    out: list[str] = []
    pt = board.piece_type_at(move.from_square)
    if board.is_castling(move):
        return ["It castles, bringing the king to safety and connecting the rooks."]
    home = 0 if board.turn == chess.WHITE else 7
    if pt in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) == home:
        out.append(f"It develops the {PIECE_NAMES[pt]}.")
    if pt == chess.PAWN and move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
        out.append("It stakes a claim in the centre.")
    if pt == chess.ROOK:
        f = chess.square_file(move.to_square)
        if not board.pieces_mask(chess.PAWN, board.turn) & chess.BB_FILES[f]:
            out.append("It puts the rook on an open file.")
    return out[:1]


def structure_notes(board: chess.Board, move: chess.Move) -> list[str]:
    """Structural consequences of a move for the side that played it."""
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    side = side_name(mover)
    notes: list[str] = []
    if (
        board.has_castling_rights(mover)
        and not after.has_castling_rights(mover)
        and not board.is_castling(move)
        and board.piece_type_at(move.from_square) == chess.KING
    ):
        notes.append("It gives up the right to castle.")
    ks_b, ks_a = king_safety(board, mover), king_safety(after, mover)
    if ks_b.get("castled") and ks_a.get("pawn_shield", 0) < ks_b.get("pawn_shield", 0) and board.piece_type_at(move.from_square) == chess.PAWN:
        notes.append("It weakens the pawn cover around the king.")
    ps_b, ps_a = pawn_structure(board)[side], pawn_structure(after)[side]
    new_iso = sorted(set(ps_a["isolated"]) - set(ps_b["isolated"]))
    new_dbl = sorted(set(ps_a["doubled_files"]) - set(ps_b["doubled_files"]))
    new_pass = sorted(set(ps_a["passed"]) - set(ps_b["passed"]))
    if new_pass:
        notes.append(f"It creates a passed pawn on {new_pass[0]}.")
    if new_dbl:
        notes.append(f"It leaves doubled pawns on the {new_dbl[0]}-file.")
    if new_iso:
        notes.append(f"It leaves an isolated pawn on {new_iso[0]}.")
    return notes[:2]


# ---------------------------------------------------------------------- main
def describe_move(
    *,
    board: chess.Board,
    uci: str,
    category: str,
    missed: bool,
    before: dict,
    after: dict,
    second_gap: float | None,
    book_entry: dict | None,
    prev_category: str | None,
    prev_board: chess.Board | None = None,
) -> dict:
    """Build the coach comment for one move.

    ``before``/``after`` are engine results for the position before and after the
    move (as produced by ``AnalysisService.engine_analysis``).
    """
    mover = board.turn
    opp = not mover
    move = chess.Move.from_uci(uci)
    san = board.san(move)
    after_board = board.copy(stack=False)
    after_board.push(move)
    cands = before.get("candidates") or []
    best = cands[0] if cands else None
    second = cands[1] if len(cands) > 1 else None
    replies = after.get("candidates") or []
    reply = replies[0] if replies else None
    eval_before = before["evaluation"].get("text")
    eval_after = after["evaluation"].get("text")
    details: list[str] = []

    if after_board.is_checkmate():
        return {"headline": f"{san} is checkmate.", "details": [f"{_name(mover)} wins the game."], "kind": "positive"}

    label = LABELS.get(category, "a move")
    headline = f"{san} is {label}."
    if category in NEGATIVE and missed:
        headline = f"{san} is {label} and misses a tactic."

    if category == "book":
        if book_entry:
            details.append(f"This is known opening theory: {book_entry['name']} ({book_entry['eco']}).")
        else:
            details.append("It's a known opening move.")
        return {"headline": headline, "details": details, "kind": "book"}

    if category in NEGATIVE:
        # 1. What the move allowed.
        if reply is not None:
            reply_move = chess.Move.from_uci(reply["uci"])
            if reply["mate"] is not None and reply["mate"] > 0:
                n = reply["mate"]
                _, sans = _play(after_board, reply["pv_uci"], min(2 * n - 1, 9))
                details.append(f"It allows a forced mate in {n}: {_line_text(after_board, sans)}.")
            else:
                played_motifs = {m["type"] for m in move_motifs(board, move)}
                reply_motifs = {m["type"]: m for m in move_motifs(after_board, reply_move)}
                tac = _tactic_after(after_board, reply["pv_uci"], opp, baseline=board)
                line = _line_text(after_board, tac["sans"])
                moved_piece = PIECE_NAMES.get(board.piece_type_at(move.from_square) or 0, "piece")
                if "piece_left_en_prise" in played_motifs and reply_move.to_square == move.to_square and after_board.is_capture(reply_move):
                    sentence = f"It leaves the {moved_piece} on {chess.square_name(move.to_square)} where it can be taken with {reply['san']}."
                    if tac["phrase"]:
                        sentence += f" After {line}, {_name(opp)} {tac['phrase']}."
                    details.append(sentence)
                elif "fork" in reply_motifs:
                    f = reply_motifs["fork"]
                    sentence = f"{_name(opp)} replies {reply['san']}, forking the {_join([_strip_color(t) for t in f['targets']])}."
                    if tac["phrase"]:
                        sentence += f" After {line}, {_name(opp)} {tac['phrase']}."
                    details.append(sentence)
                elif "discovered_attack" in reply_motifs or "discovered_check" in reply_motifs:
                    sentence = f"{_name(opp)} replies {reply['san']} with a discovered attack."
                    if tac["phrase"]:
                        sentence += f" After {line}, {_name(opp)} {tac['phrase']}."
                    details.append(sentence)
                elif tac["phrase"]:
                    details.append(f"{_name(opp)} replies {reply['san']}, and after {line} {_name(opp)} {tac['phrase']}.")
                else:
                    details.append(
                        f"There's no immediate tactic, but the engine's reply {reply['san']} leaves "
                        f"{assess(eval_after)} (it was {assess(eval_before)})."
                    )
                    details.extend(structure_notes(board, move))
        # 2. What was better.
        if best is not None and best["uci"] != uci:
            best_move = chess.Move.from_uci(best["uci"])
            lead = "This misses" if missed else "Better was"
            if best["mate"] is not None and best["mate"] > 0:
                n = best["mate"]
                _, sans = _play(board, best["pv_uci"], min(2 * n - 1, 9))
                details.append(f"{lead} {best['san']}, which forces mate in {n}: {_line_text(board, sans)}.")
            else:
                tac = _tactic_after(board, best["pv_uci"], mover, baseline=prev_board)
                if tac["phrase"]:
                    details.append(f"{lead} {best['san']}, which {tac['phrase']} after {_line_text(board, tac['sans'])}.")
                else:
                    mp = _motif_phrase(board, best_move)
                    keep = assess(best.get("white_eval_text"))
                    if mp:
                        details.append(f"{lead} {best['san']}, which {mp} and keeps {keep} ({best['white_eval_text']}).")
                    else:
                        details.append(f"{lead} {best['san']} ({best['white_eval_text']}), keeping {keep}.")
        details.append(f"Evaluation: {eval_before} → {eval_after} (White's view).")
        return {"headline": headline, "details": details, "kind": "negative"}

    # Positive categories.
    mp = _motif_phrase(board, move)
    if category == "brilliant":
        worst_board = after_board
        b = after_board.copy(stack=False)
        worst = material_points(b, mover) - material_points(b, opp)
        if reply is not None:
            for u in reply["pv_uci"][:4]:
                mv = chess.Move.from_uci(u)
                if mv not in b.legal_moves:
                    break
                b.push(mv)
                m = material_points(b, mover) - material_points(b, opp)
                if m < worst:
                    worst, worst_board = m, b.copy(stack=False)
        ch = material_change(board, worst_board, opp)
        given_phrase = trade_phrase(ch)
        given = given_phrase[len("wins "):] if given_phrase else "material"
        line = ""
        if reply is not None:
            _, sans = _play(after_board, reply["pv_uci"], 4)
            line = _line_text(after_board, sans)
        details.append(
            f"It's a sound sacrifice: {_name(mover)} gives up {given}, and the engine still rates the result as {assess(eval_after)}"
            + (f" after {line}." if line else ".")
        )
    elif category == "strong":
        details.append("It's the only move that keeps the position together.")
        if second is not None:
            details.append(f"The next best option, {second['san']}, scores {second_gap or 0:.0f}% lower in winning chances.")
    elif category == "best":
        details.append("It's the engine's top choice.")
    elif category == "excellent" and best is not None:
        details.append(f"It's nearly as strong as the engine's choice, {best['san']}.")
    elif category == "good" and best is not None:
        details.append(f"{best['san']} was a little more precise ({best['white_eval_text']}).")

    if mp:
        details.append(f"It {mp}.")
    mover_win_after = after["evaluation"].get("white_win_probability")
    if mover_win_after is not None and mover == chess.BLACK:
        mover_win_after = 100 - mover_win_after
    if category in ("best", "strong", "excellent") and reply is not None and (mover_win_after is None or mover_win_after >= 40):
        tac = _tactic_after(board, [uci] + reply["pv_uci"], mover, 7, baseline=prev_board)
        if tac["phrase"]:
            details.append(f"After {_line_text(board, tac['sans'])}, {_name(mover)} {tac['phrase']}.")
            if prev_category in NEGATIVE:
                details.append("It punishes the previous move.")
    if category not in ("brilliant",):
        notes = character_notes(board, move) + structure_notes(board, move)
        details.extend(notes[:2])
    details.append(f"The engine now sees {assess(eval_after)}.")
    return {"headline": headline, "details": details, "kind": "positive"}
