"""Check Claude's structured output against the engine facts it was given."""

from __future__ import annotations

import re

import chess
from pydantic import ValidationError

from .schemas import GameReviewExplanation, PositionExplanation

SAN_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8]=[QRBN])[+#]?(?![A-Za-z0-9])"
)


def norm_san(san: str | None) -> str:
    if not san:
        return ""
    s = san.strip().rstrip("!?+#")
    s = re.sub(r"^\d+\.(\.\.)?\s*", "", s)  # drop move numbers like "12." or "12..."
    return s.replace("0-0-0", "O-O-O").replace("0-0", "O-O")


def _allowed_moves(analysis: dict, history_san: list[str] | None) -> set[str]:
    allowed: set[str] = set()
    board = chess.Board(analysis["fen"])
    for mv in board.legal_moves:
        allowed.add(norm_san(board.san(mv)))
    for c in analysis["engine"]["candidates"]:
        allowed.update(norm_san(s) for s in c["pv_san"])
    threat = (analysis.get("tactics") or {}).get("threat")
    if threat:
        allowed.update(norm_san(s) for s in threat.get("line_san", []))
    op = analysis.get("opening")
    if op:
        allowed.update(norm_san(c["san"]) for c in op.get("continuations", []))
        allowed.update(norm_san(t) for t in re.split(r"\s+", op.get("line", "")) if t and not t[0].isdigit())
    allowed.update(norm_san(s) for s in (history_san or []))
    return allowed


def _texts(obj) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_texts(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_texts(v))
    return out


def validate_position_explanation(data: dict, analysis: dict, history_san: list[str] | None = None) -> dict:
    """Returns {valid, errors, warnings, unverified_moves}. Errors trigger one correction retry."""
    errors: list[str] = []
    warnings: list[str] = []
    try:
        model = PositionExplanation.model_validate(data)
    except ValidationError as exc:
        return {"valid": False, "errors": [f"schema: {e['loc']}: {e['msg']}" for e in exc.errors()[:8]], "warnings": [], "unverified_moves": []}

    cands = analysis["engine"]["candidates"]
    if not cands:
        errors.append("The engine returned no candidate moves; there is no best move to explain.")
    else:
        best = cands[0]
        if norm_san(model.best_move.san) != norm_san(best["san"]):
            errors.append(f"best_move.san must be '{best['san']}' (engine's top move), not '{model.best_move.san}'.")
        expected_reply = best["pv_san"][1] if len(best["pv_san"]) > 1 else None
        got = norm_san(model.opponent_response.san) or None
        if expected_reply and got and got != norm_san(expected_reply):
            errors.append(f"opponent_response.san must be '{expected_reply}' (second move of the best line).")
        elif expected_reply is None and got:
            warnings.append("opponent_response gives a move although the best line has no reply.")
        expected_alts = [norm_san(c["san"]) for c in cands[1:3]]
        got_alts = [norm_san(a.san) for a in model.alternatives]
        for alt in got_alts:
            if alt not in expected_alts:
                errors.append(f"alternative '{alt}' is not among the engine's 2nd/3rd candidates {expected_alts}.")
        missing = [a for a in expected_alts if a not in got_alts]
        if missing:
            warnings.append(f"alternatives omit engine candidates: {missing}.")
        cand_sans = [norm_san(c["san"]) for c in cands]
        for d in model.candidate_details:
            if norm_san(d.san) not in cand_sans:
                errors.append(f"candidate_details entry '{d.san}' is not an engine candidate.")

    allowed = _allowed_moves(analysis, history_san)
    unverified = sorted({norm_san(m.group(1)) for t in _texts(data) for m in SAN_TOKEN.finditer(t)} - allowed)
    if unverified:
        warnings.append("Moves mentioned that are not in the engine lines or legal here: " + ", ".join(unverified))
    return {"valid": not errors, "errors": errors, "warnings": warnings, "unverified_moves": unverified}


def validate_review_explanation(data: dict, review: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        model = GameReviewExplanation.model_validate(data)
    except ValidationError as exc:
        return {"valid": False, "errors": [f"schema: {e['loc']}: {e['msg']}" for e in exc.errors()[:8]], "warnings": []}
    by_ply = {m["ply"]: m for m in review["moves"]}
    for section in (model.strongest_moments, model.key_mistakes):
        for item in section:
            m = by_ply.get(item.ply)
            if m is None:
                errors.append(f"ply {item.ply} does not exist in this game.")
            elif norm_san(item.san) != norm_san(m["san"]):
                errors.append(f"ply {item.ply} was {m['san']}, not {item.san}.")
    for item in model.key_mistakes:
        m = by_ply.get(item.ply)
        if m and m.get("category") not in ("blunder", "mistake", "inaccuracy", "missed_tactic"):
            warnings.append(f"ply {item.ply} is listed as a mistake but the engine classified it as {m.get('category')}.")
        if m and item.better and m.get("best_san") and norm_san(item.better) != norm_san(m["best_san"]):
            errors.append(f"For ply {item.ply} the engine's better move is {m['best_san']}, not {item.better}.")
    for item in model.missed_opportunities:
        if item.ply not in by_ply:
            errors.append(f"missed opportunity at ply {item.ply} does not exist.")
    return {"valid": not errors, "errors": errors, "warnings": warnings}
