"""Convert raw UCI info dicts into validated, UI-ready analysis structures."""

from __future__ import annotations

import chess
import chess.engine

from ..chesscore.notation import format_eval, win_probability
from ..chesscore.position import side_name

MATE_SCORE = 100_000


def _score_parts(score: chess.engine.PovScore, color: chess.Color) -> tuple[int | None, int | None]:
    s = score.pov(color)
    mate = s.mate()
    if mate is not None:
        return None, mate
    return s.score(), None


def candidate_from_info(board: chess.Board, info: chess.engine.InfoDict, rank: int) -> dict | None:
    """Build a candidate entry; returns None if the PV is missing or illegal."""
    pv: list[chess.Move] = list(info.get("pv") or [])
    score = info.get("score")
    if not pv or score is None:
        return None
    first = pv[0]
    if first not in board.legal_moves:  # every engine move is validated against the position
        return None
    b = board.copy(stack=False)
    sans, ucis = [], []
    for mv in pv:
        if mv not in b.legal_moves:
            break
        sans.append(b.san(mv))
        ucis.append(mv.uci())
        b.push(mv)
    stm = board.turn
    cp, mate = _score_parts(score, stm)
    wcp, wmate = _score_parts(score, chess.WHITE)
    return {
        "rank": rank,
        "uci": first.uci(),
        "san": sans[0],
        "score_cp": cp,
        "mate": mate,
        "eval_text": format_eval(cp, mate),
        "white_cp": wcp,
        "white_mate": wmate,
        "white_eval_text": format_eval(wcp, wmate),
        "win_probability": round(win_probability(cp, mate), 1),
        "pv_uci": ucis,
        "pv_san": sans,
        "depth": info.get("depth"),
        "seldepth": info.get("seldepth"),
    }


def build_engine_result(
    board: chess.Board,
    infos: list[chess.engine.InfoDict],
    *,
    elapsed: float,
    engine_name: str,
    preset: str,
    depth_limit: int | None,
    time_limit_ms: int | None,
) -> dict:
    candidates = []
    for i, info in enumerate(infos, start=1):
        c = candidate_from_info(board, info, i)
        if c is not None:
            candidates.append(c)
    # Re-rank by score from the mover's view in case the engine returned stale ordering.
    def key(c: dict) -> float:
        if c["mate"] is not None:
            return MATE_SCORE - c["mate"] if c["mate"] > 0 else -MATE_SCORE - c["mate"]
        return c["score_cp"] or 0

    candidates.sort(key=key, reverse=True)
    for i, c in enumerate(candidates, start=1):
        c["rank"] = i
    top = infos[0] if infos else {}
    depth = max((i.get("depth") or 0) for i in infos) if infos else 0
    best = candidates[0] if candidates else None
    return {
        "fen": board.fen(),
        "side_to_move": side_name(board.turn),
        "engine": engine_name,
        "preset": preset,
        "depth": depth,
        "seldepth": top.get("seldepth"),
        "nodes": top.get("nodes"),
        "nps": top.get("nps"),
        "time_ms": int(elapsed * 1000),
        "limits": {"depth": depth_limit, "time_ms": time_limit_ms},
        "candidates": candidates,
        "best_move": best,
        "evaluation": {
            "white_cp": best["white_cp"] if best else None,
            "white_mate": best["white_mate"] if best else None,
            "text": best["white_eval_text"] if best else "?",
            "pov_text": best["eval_text"] if best else "?",
            "white_win_probability": round(win_probability(best["white_cp"], best["white_mate"]), 1) if best else 50.0,
        },
    }


def terminal_result(board: chess.Board, engine_name: str, preset: str) -> dict:
    """Result for positions with no legal moves (mate/stalemate): no engine call needed."""
    if board.is_checkmate():
        winner_white = board.turn == chess.BLACK
        text = "1-0 (checkmate)" if winner_white else "0-1 (checkmate)"
        evaluation = {
            "white_cp": None,
            "white_mate": 0,
            "text": text,
            "pov_text": "checkmated",
            "white_win_probability": 100.0 if winner_white else 0.0,
        }
    else:
        evaluation = {"white_cp": 0, "white_mate": None, "text": "½-½ (stalemate)" if board.is_stalemate() else "0.00", "pov_text": "0.00", "white_win_probability": 50.0}
    return {
        "fen": board.fen(),
        "side_to_move": side_name(board.turn),
        "engine": engine_name,
        "preset": preset,
        "depth": 0,
        "seldepth": None,
        "nodes": 0,
        "nps": None,
        "time_ms": 0,
        "limits": {"depth": None, "time_ms": None},
        "candidates": [],
        "best_move": None,
        "evaluation": evaluation,
    }
