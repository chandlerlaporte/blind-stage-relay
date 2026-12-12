"""Position validation, move application and analysis endpoints."""

from __future__ import annotations

import chess
from fastapi import APIRouter, HTTPException

from ...analysis.service import AnalysisBlocked
from ...chesscore.position import game_state, parse_fen, validate_fen
from ..deps import State
from ..models import AnalyzeBody, ExplainBody, FenBody, IdentifyBody, MoveBody
from ..state import AppState

router = APIRouter()


def _legal(board: chess.Board) -> list[dict]:
    return [{"uci": m.uci(), "san": board.san(m)} for m in board.legal_moves]


@router.post("/position/validate")
def validate(body: FenBody, st: AppState = State) -> dict:
    res = validate_fen(body.fen)
    out = res.to_dict()
    if res.valid:
        board = chess.Board(res.fen)
        out["game_state"] = game_state(board)
        out["legal_moves"] = _legal(board)
        out["opening"] = st.book.identify(board)
    return out


@router.post("/position/move")
def apply_move(body: MoveBody) -> dict:
    board = parse_fen(body.fen)
    move: chess.Move | None = None
    try:
        move = chess.Move.from_uci(body.move)
        if move not in board.legal_moves:
            move = None
    except ValueError:
        move = None
    if move is None:
        try:
            move = board.parse_san(body.move)
        except ValueError:
            raise HTTPException(422, {"error": "illegal_move", "message": f"'{body.move}' is not a legal move here."})
    san = board.san(move)
    board.push(move)
    return {"fen": board.fen(), "san": san, "uci": move.uci(), "game_state": game_state(board), "legal_moves": _legal(board)}


async def _analyze(body: AnalyzeBody, st: AppState) -> dict:
    progress = None
    if body.request_id:
        rid = body.request_id

        async def progress(p: dict) -> None:
            st.hub.publish("analysis.progress", {"request_id": rid, **p})

    try:
        result = await st.analysis.analyze(
            body.fen,
            source=body.source,
            preset=body.preset,
            depth=body.depth,
            time_ms=body.time_ms,
            multipv=body.multipv,
            history_uci=body.history_uci,
            include_threats=body.include_threats,
            on_progress=progress,
        )
    except AnalysisBlocked as exc:
        raise HTTPException(403, {"error": "blocked", **exc.decision})
    st.record_session_position(body.source, result["epd"], result["fen"])
    return result


@router.post("/analysis")
async def analyze(body: AnalyzeBody, st: AppState = State) -> dict:
    return await _analyze(body, st)


@router.post("/analysis/explain")
async def explain(body: ExplainBody, st: AppState = State) -> dict:
    analysis = await _analyze(AnalyzeBody(**body.model_dump(exclude={"history_san", "force_offline"})), st)
    explanation = await st.analyst.explain_position(analysis, body.history_san, force_offline=body.force_offline)
    return {"analysis": analysis, "explanation": explanation}


@router.post("/openings/identify")
def identify(body: IdentifyBody, st: AppState = State) -> dict:
    board = parse_fen(body.fen)
    return {"opening": st.book.identify(board, body.history_uci)}
