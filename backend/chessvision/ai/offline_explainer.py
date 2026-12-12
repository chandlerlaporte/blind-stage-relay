"""Rule-based explanations used when Claude is disabled or unavailable (demo mode).

Output follows the same schema as Claude's so the UI renders both identically,
but it is clearly labelled as generated from templates over engine facts.
"""

from __future__ import annotations

import chess

from ..chesscore.features import PIECE_NAMES

_MOTIF_TEXT = {
    "checkmate": "delivers checkmate",
    "check": "gives check",
    "discovered_check": "unleashes a discovered check",
    "double_check": "gives double check",
    "capture": "captures material",
    "fork": "creates a fork",
    "discovered_attack": "opens a discovered attack",
    "promotion": "promotes a pawn",
    "piece_left_en_prise": "leaves a piece where it can be taken",
}


def _assess(text: str) -> str:
    if text.startswith("#") or text.startswith("+#"):
        return "a forced mate for White"
    if text.startswith("-#"):
        return "a forced mate for Black"
    try:
        v = float(text)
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


def _move_character(board: chess.Board, san: str) -> list[str]:
    try:
        mv = board.parse_san(san)
    except ValueError:
        return []
    out = []
    pt = board.piece_type_at(mv.from_square)
    if board.is_castling(mv):
        out.append("castles, tucking the king away and connecting the rooks")
        return out
    from_rank = chess.square_rank(mv.from_square)
    home = 0 if board.turn == chess.WHITE else 7
    if pt in (chess.KNIGHT, chess.BISHOP) and from_rank == home:
        out.append(f"develops the {PIECE_NAMES[pt]}")
    if pt == chess.PAWN and mv.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
        out.append("stakes a claim in the centre")
    if pt == chess.ROOK:
        f = chess.square_file(mv.to_square)
        if not board.pieces_mask(chess.PAWN, board.turn) & chess.BB_FILES[f]:
            out.append("puts the rook on an open file")
    to_f, to_r = chess.square_file(mv.to_square), chess.square_rank(mv.to_square)
    if pt in (chess.KNIGHT, chess.BISHOP, chess.QUEEN) and 2 <= to_f <= 5 and 2 <= to_r <= 5:
        out.append(f"centralises the {PIECE_NAMES[pt]}")
    return out


def explain_position_offline(analysis: dict) -> dict:
    eng = analysis["engine"]
    board = chess.Board(analysis["fen"])
    side = eng["side_to_move"]
    cands = eng["candidates"]
    bd = analysis["breakdown"]
    tac = analysis["tactics"]
    lines = {cl["san"]: cl for cl in tac.get("candidate_lines", [])}
    if not cands:
        state = analysis.get("game_state", {})
        msg = "The game is over." if state.get("is_game_over") else "No engine candidates are available."
        return {
            "summary": msg,
            "best_move": {"san": "", "why_best": msg},
            "strategic_purpose": "",
            "tactical_ideas": [],
            "opponent_response": {"san": None, "explanation": ""},
            "alternatives": [],
            "candidate_details": [],
            "long_term_plan": "",
            "weaknesses": [],
            "confidence": "low",
            "uncertainty_notes": ["Offline template explanation."],
        }
    best = cands[0]
    line = lines.get(best["san"], {"plies": [], "material_swing_for_side_to_move": 0})
    first_motifs = [m["type"] for m in (line["plies"][0]["motifs"] if line["plies"] else [])]
    later = [(p["san"], m["type"]) for p in line["plies"][1:] for m in p["motifs"] if m["type"] in ("fork", "checkmate", "discovered_attack", "promotion")]
    character = _move_character(board, best["san"])
    why = [f"{best['san']} is Stockfish's first choice at depth {eng['depth']} ({best['eval_text']} for {side})."]
    if first_motifs:
        why.append("The move " + ", ".join(_MOTIF_TEXT.get(m, m) for m in first_motifs) + ".")
    if line["material_swing_for_side_to_move"] > 0:
        why.append(f"The main line wins about {line['material_swing_for_side_to_move']} point(s) of material.")
    tactical = []
    for m in first_motifs:
        tactical.append({"motif": m, "description": f"{best['san']} {_MOTIF_TEXT.get(m, m)}."})
    for san, m in later[:3]:
        tactical.append({"motif": m, "description": f"Later in the main line, {san} {_MOTIF_TEXT.get(m, m)}."})
    for p in tac.get("pins", [])[:2]:
        tactical.append({"motif": p["kind"], "description": f"The {p['attacker']} pins the {p['front']} against the {p['behind']}."})
    for color in ("white", "black"):
        for h in tac["hanging"][color][:2]:
            tactical.append({"motif": "hanging_piece", "description": f"The {color} {h['piece']} on {h['square']} is {h['reason'].replace('_', ' ')}."})
    threat = tac.get("threat")
    if threat and threat.get("significant"):
        tactical.append({"motif": "threat", "description": threat["explanation"] + "."})
    reply = best["pv_san"][1] if len(best["pv_san"]) > 1 else None
    alts = []
    details = []
    for c in cands:
        gap = None
        if best["score_cp"] is not None and c["score_cp"] is not None:
            gap = (best["score_cp"] - c["score_cp"]) / 100
        cl = lines.get(c["san"], {"plies": []})
        motifs = sorted({m["type"] for p in cl["plies"][:3] for m in p["motifs"]})
        details.append(
            {
                "san": c["san"],
                "strategic_purpose": ("It " + " and ".join(_move_character(board, c["san"])) + ".") if _move_character(board, c["san"]) else "A quiet improving move according to the engine.",
                "tactical_consequences": ("The line features: " + ", ".join(m.replace("_", " ") for m in motifs) + ".") if motifs else "No forcing tactics in the first moves of the line.",
                "advantages": [f"Engine evaluation {c['eval_text']} for {side}."],
                "disadvantages": [] if c["rank"] == 1 else ([f"About {gap:.2f} pawns weaker than {best['san']}."] if gap is not None else ["Evaluated below the best move."]),
            }
        )
        if c["rank"] > 1:
            alts.append(
                {
                    "san": c["san"],
                    "assessment": f"Evaluated {c['eval_text']} for {side}.",
                    "compared_to_best": _compare(best, c, gap),
                }
            )
    plan_bits = []
    for color in ("white", "black"):
        ps = bd["pawn_structure"][color]
        if ps["passed"]:
            plan_bits.append(f"{color.capitalize()} can try to advance the passed pawn(s) on {', '.join(ps['passed'])}.")
    ks = bd["king_safety"]
    weaker = "white" if ks["white"]["score"] < ks["black"]["score"] - 15 else "black" if ks["black"]["score"] < ks["white"]["score"] - 15 else None
    if weaker:
        plan_bits.append(f"The {weaker} king is the less secure one, so play against it is a long-term theme.")
    plan_bits.extend(bd["center_control"]["notes"])
    weaknesses = []
    for color in ("white", "black"):
        ps = bd["pawn_structure"][color]
        if ps["isolated"]:
            weaknesses.append({"side": color, "description": f"Isolated pawn(s) on {', '.join(ps['isolated'])}."})
        if ps["doubled_files"]:
            weaknesses.append({"side": color, "description": f"Doubled pawns on the {', '.join(ps['doubled_files'])}-file."})
        if ks[color]["score"] < 50:
            weaknesses.append({"side": color, "description": "King safety is a concern: " + " ".join(ks[color].get("notes", [])[:2])})
    return {
        "summary": f"{side.capitalize()} to move. Stockfish assesses {_assess(eng['evaluation']['text'])} ({eng['evaluation']['text']}, depth {eng['depth']}).",
        "best_move": {"san": best["san"], "why_best": " ".join(why)},
        "strategic_purpose": ("The move " + " and ".join(character) + ".") if character else "The engine prefers this move for concrete reasons in its main line; the template explainer cannot describe a deeper plan.",
        "tactical_ideas": tactical,
        "opponent_response": {"san": reply, "explanation": (f"The engine expects {reply} in reply, continuing {' '.join(best['pv_san'][1:6])}." if reply else "No reply is needed.")},
        "alternatives": alts,
        "candidate_details": details,
        "long_term_plan": " ".join(plan_bits) or "No clear long-term imbalance stands out.",
        "weaknesses": weaknesses,
        "confidence": "medium",
        "uncertainty_notes": ["Generated offline from engine and board facts using templates; enable Claude for a coach-style explanation."],
    }


def explain_review_offline(review: dict) -> dict:
    moves = review["moves"]
    good = sorted([m for m in moves if m.get("category") in ("brilliant", "strong")], key=lambda m: -m.get("stakes", 0))[:3]
    bad = sorted([m for m in moves if m.get("category") in ("blunder", "mistake", "inaccuracy")], key=lambda m: -m["win_loss"])[:3]
    missed = [m for m in moves if m.get("category") == "missed_tactic" or m.get("missed_tactic")][:3]
    s = review["summary"]
    topics = []
    motifs = [m.get("motif") for m in moves if m.get("motif")]
    if any("fork" in (x or "") for x in motifs):
        topics.append("Knight and queen forks")
    if any(m.get("category") == "blunder" for m in moves):
        topics.append("Blunder checks: look for checks, captures and threats before each move")
    if review.get("phases", {}).get("endgame"):
        topics.append("Basic endgame technique")
    topics.append("Opening principles in your repertoire")
    op = review.get("opening")
    return {
        "overview": f"White accuracy {s['white']['accuracy']}%, Black accuracy {s['black']['accuracy']}%. This summary was generated offline from the engine review.",
        "strongest_moments": [{"ply": m["ply"], "san": m["san"], "explanation": f"Classified as {m['category']} by the engine review."} for m in good],
        "key_mistakes": [{"ply": m["ply"], "san": m["san"], "better": m.get("best_san"), "explanation": f"{m['category'].capitalize()}: the winning chances dropped by {m['win_loss']:.0f}%."} for m in bad],
        "missed_opportunities": [{"ply": m["ply"], "missed": m.get("best_san") or "", "explanation": "The engine found a forcing tactical continuation here."} for m in missed],
        "opening_observations": f"Opening: {op['name']} ({op['eco']})." if op else "The opening is not in the database.",
        "middlegame_observations": "See the classified moves for the turning points.",
        "endgame_observations": "An endgame was reached." if review.get("phases", {}).get("endgame") else "The game did not reach an endgame.",
        "learning_topics": topics,
        "uncertainty_notes": ["Offline template summary; enable Claude for a narrative review."],
    }


def _compare(best: dict, c: dict, gap: float | None) -> str:
    """How an alternative compares with the best move, in words, from engine scores only."""
    b = best["san"]
    if gap is not None:
        return f"{gap:.2f} pawns worse than {b}." if gap > 0.05 else f"Close in value to {b}; a matter of style."
    bm, cm = best.get("mate"), c.get("mate")
    if bm is not None and bm > 0:
        if cm is not None and cm > 0:
            return f"Also mates, but in {cm} instead of {bm}." if cm != bm else f"Mates as quickly as {b}."
        if cm is not None and cm < 0:
            return f"Throws away the forced mate after {b} and allows mate instead."
        return f"Misses the forced mate in {bm} that {b} gives."
    if cm is not None and cm < 0:
        return f"Allows a forced mate in {abs(cm)}, while {b} avoids it."
    return f"Evaluated below {b}."
