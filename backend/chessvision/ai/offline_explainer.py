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


_PHASE_WORDS = ((4.0, "accurate"), (8.0, "mostly solid with a few imprecisions"), (1e9, "costly"))


def _phase_word(avg_loss: float) -> str:
    return next(w for limit, w in _PHASE_WORDS if avg_loss < limit)


def _move_label(m: dict) -> str:
    n = m.get("move_number") or (m["ply"] + 1) // 2
    return f"{n}{'.' if m['color'] == 'white' else '...'} {m['san']}"


def _first_detail(m: dict) -> str:
    c = m.get("comment") or {}
    details = c.get("details") or []
    return details[0] if details else (c.get("headline") or f"Classified as {m['category']} by the engine review.")


def explain_review_offline(review: dict) -> dict:
    moves = review["moves"]
    s = review["summary"]
    result = review.get("result") or "*"
    result_text = {"1-0": "White won", "0-1": "Black won", "1/2-1/2": "The game was drawn"}.get(result, "The game has no recorded result")
    wa, ba = s["white"].get("accuracy"), s["black"].get("accuracy")
    overview = [f"{result_text}. White's accuracy was {wa}% and Black's was {ba}%." if wa is not None and ba is not None else f"{result_text}."]
    bad_all = sorted([m for m in moves if m.get("category") in ("blunder", "mistake", "inaccuracy")], key=lambda m: -m["win_loss"])
    if bad_all:
        mm = bad_all[0]
        overview.append(f"The costliest move was {_move_label(mm)} ({mm['category']}): {_first_detail(mm)}")
    else:
        overview.append("Neither side made an inaccuracy or worse according to the engine.")
    for color in ("white", "black"):
        c = s[color]["counts"]
        plural = {"blunder": "blunders", "mistake": "mistakes", "inaccuracy": "inaccuracies"}
        errs = [f"{c[k]} {k if c[k] == 1 else plural[k]}" for k in ("blunder", "mistake", "inaccuracy") if c.get(k)]
        if errs:
            overview.append(f"{color.capitalize()} made {', '.join(errs)}.")

    good = sorted([m for m in moves if m.get("category") in ("brilliant", "strong")], key=lambda m: -m.get("stakes", 0))[:3]
    if len(good) < 3:
        extra = [m for m in moves if m.get("category") == "best" and len((m.get("comment") or {}).get("details") or []) > 2 and m not in good]
        good += extra[: 3 - len(good)]
    bad = bad_all[:4]
    missed = [m for m in moves if m.get("missed_tactic")][:3]

    phases = review.get("phases", {})
    def phase_text(name: str) -> str:
        ph = phases.get(name)
        if not ph:
            return "The game did not reach an endgame." if name == "endgame" else f"No {name} phase was recorded."
        w, b = ph["white_avg_loss"], ph["black_avg_loss"]
        worst = [m for m in bad_all if m.get("phase") == name][:1]
        text = f"White's play was {_phase_word(w)} (average loss {w:.1f}% per move) and Black's was {_phase_word(b)} ({b:.1f}%)."
        if worst:
            text += f" The key error was {_move_label(worst[0])}: {_first_detail(worst[0])}"
        return text

    op = review.get("opening")
    if op:
        opening = f"The game opened with the {op['name']} ({op['eco']})."
        bu = review.get("book_until_ply") or 0
        if bu:
            opening += f" Both sides followed known theory for {bu} half-moves."
        opening += " " + phase_text("opening")
    else:
        opening = "This opening is not in the database, so no opening name is given. " + phase_text("opening")

    motifs = {m.get("motif") or "" for m in bad_all}
    topics = []
    if any("fork" in x for x in motifs):
        topics.append("Forks: before each move, check which of your pieces a knight or queen could attack at once.")
    if "hung_material" in motifs or any(m.get("motif") == "hung_material" for m in bad_all):
        topics.append("Blunder check: make sure the piece you move is protected and that nothing else is left loose.")
    if "allowed_mate" in motifs:
        topics.append("King safety and common mating patterns.")
    if missed or any(x.startswith("missed_") for x in motifs):
        topics.append("Tactics: look at every check, capture and threat for both sides.")
    if phases.get("endgame") and max(phases["endgame"]["white_avg_loss"], phases["endgame"]["black_avg_loss"]) >= 8:
        topics.append("Endgame technique.")
    if phases.get("opening") and max(phases["opening"]["white_avg_loss"], phases["opening"]["black_avg_loss"]) >= 8:
        topics.append("Opening principles: develop pieces, control the centre, castle early.")
    if not topics:
        topics.append("Keep reviewing games: no recurring error pattern stood out in this one.")

    return {
        "overview": " ".join(overview),
        "strongest_moments": [{"ply": m["ply"], "san": m["san"], "explanation": " ".join([(m.get("comment") or {}).get("headline", "")] + ((m.get("comment") or {}).get("details") or [])[:2]).strip()} for m in good],
        "key_mistakes": [{"ply": m["ply"], "san": m["san"], "better": m.get("best_san"), "explanation": " ".join(((m.get("comment") or {}).get("details") or [_first_detail(m)])[:2])} for m in bad],
        "missed_opportunities": [
            {"ply": m["ply"], "missed": m.get("best_san") or "", "explanation": next((d for d in (m.get("comment") or {}).get("details", []) if d.startswith("This misses")), "The engine found a forcing tactical continuation here.")}
            for m in missed
        ],
        "opening_observations": opening,
        "middlegame_observations": phase_text("middlegame"),
        "endgame_observations": phase_text("endgame"),
        "learning_topics": topics,
        "uncertainty_notes": ["Written from the engine review without Claude: every comment restates engine lines and board facts."],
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
