"""PGN import, game library and game review endpoints."""

from __future__ import annotations

import chess
from fastapi import APIRouter, HTTPException

from ...analysis.review import ReviewRefused
from ...analysis.stats import compute_stats
from ...chesscore.pgn_io import PgnError, parse_pgn
from ..deps import State
from ...online import OnlineImportError, fetch_finished_games
from ..models import ExplainReviewBody, OnlineImportBody, PgnImportBody, ReviewBody
from ..state import AppState

router = APIRouter()


def _import_pgn_text(st: AppState, pgn: str, source: str) -> list[dict]:
    games = parse_pgn(pgn)
    out = []
    for g in games:
        dup = st.repos.games.find_by_hash(g["pgn_hash"])
        gid = dup if dup is not None else st.repos.games.insert(
            pgn_hash=g["pgn_hash"], pgn=g["pgn"], headers=g["headers"], moves=g["moves"], source=source
        )
        if dup is None and g["start_fen"] == chess.STARTING_FEN and g["moves"]:
            final = chess.Board(g["moves"][-1]["fen_after"])
            op = st.book.identify(final, [m["uci"] for m in g["moves"]])
            if op:
                st.repos.games.update_opening(gid, op["eco"], op["name"])
        out.append(
            {
                "id": gid,
                "duplicate": dup is not None,
                "white": g["headers"].get("White"),
                "black": g["headers"].get("Black"),
                "result": g["result"],
                "date": g["headers"].get("Date"),
                "plies": len(g["moves"]),
                "warnings": g["errors"],
            }
        )
    return out


@router.post("/games/import")
def import_pgn(body: PgnImportBody, st: AppState = State) -> dict:
    try:
        out = _import_pgn_text(st, body.pgn, body.source)
    except PgnError as exc:
        raise HTTPException(422, {"error": "invalid_pgn", "message": str(exc)})
    return {"games": out, "imported": sum(1 for g in out if not g["duplicate"]), "duplicates": sum(1 for g in out if g["duplicate"])}


@router.post("/games/import/online")
async def import_online(body: OnlineImportBody, st: AppState = State) -> dict:
    """Fetch a player's latest finished games from Chess.com or Lichess (public APIs, no login)."""
    try:
        pgns = await fetch_finished_games(body.site, body.username, body.max_games, transport=st.online_transport)
    except OnlineImportError as exc:
        raise HTTPException(exc.status, {"error": exc.code, "message": exc.message})
    out: list[dict] = []
    for pgn in pgns:  # newest first
        try:
            out.extend(_import_pgn_text(st, pgn, body.site))
        except PgnError:
            continue
    return {
        "site": body.site,
        "username": body.username,
        "fetched": len(pgns),
        "games": out,
        "imported": sum(1 for g in out if not g["duplicate"]),
        "duplicates": sum(1 for g in out if g["duplicate"]),
        "newest_id": out[0]["id"] if out else None,
    }


@router.get("/games")
def list_games(st: AppState = State) -> dict:
    return {"games": st.repos.games.list()}


def _game_or_404(st: AppState, game_id: int) -> dict:
    game = st.repos.games.get(game_id)
    if game is None:
        raise HTTPException(404, {"error": "not_found", "message": "Game not found."})
    return game


@router.get("/games/{game_id}")
def get_game(game_id: int, st: AppState = State) -> dict:
    game = _game_or_404(st, game_id)
    parsed = parse_pgn(game["pgn"])[0]
    review = st.repos.reviews.get(game_id)
    return {
        "game": game,
        "start_fen": parsed["start_fen"],
        "moves": [{k: m[k] for k in ("ply", "san", "uci", "color", "fen_before", "fen_after")} for m in parsed["moves"]],
        "review": review["review"] if review else None,
        "review_id": review["id"] if review else None,
    }


@router.delete("/games/{game_id}")
def delete_game(game_id: int, st: AppState = State) -> dict:
    if not st.repos.games.delete(game_id):
        raise HTTPException(404, {"error": "not_found", "message": "Game not found."})
    return {"deleted": game_id}


@router.post("/games/{game_id}/review")
async def start_review(game_id: int, body: ReviewBody, st: AppState = State) -> dict:
    _game_or_404(st, game_id)
    try:
        job = st.review.start(game_id, force=body.force)
    except ReviewRefused as exc:
        raise HTTPException(403, {"error": "blocked", "reason_code": exc.code, "message": exc.message})
    return job.to_dict()


@router.get("/reviews/jobs/{job_id}")
def review_job(job_id: str, st: AppState = State) -> dict:
    job = st.review.jobs.get(job_id)
    if job is None:
        raise HTTPException(404, {"error": "not_found", "message": "Unknown review job."})
    return job.to_dict()


@router.post("/reviews/jobs/{job_id}/cancel")
def cancel_review(job_id: str, st: AppState = State) -> dict:
    return {"cancelled": st.review.cancel(job_id)}


@router.get("/games/{game_id}/review")
def get_review(game_id: int, st: AppState = State) -> dict:
    _game_or_404(st, game_id)
    review = st.repos.reviews.get(game_id)
    if review is None:
        raise HTTPException(404, {"error": "not_reviewed", "message": "This game has not been reviewed yet."})
    return {"review_id": review["id"], "review": review["review"], "created_at": review["created_at"]}


@router.post("/games/{game_id}/review/explain")
async def explain_review(game_id: int, body: ExplainReviewBody, st: AppState = State) -> dict:
    game = _game_or_404(st, game_id)
    review = st.repos.reviews.get(game_id)
    if review is None:
        raise HTTPException(404, {"error": "not_reviewed", "message": "Review the game before asking for a summary."})
    return await st.analyst.explain_review(review["review"], game, force_offline=body.force_offline)


@router.get("/stats")
def stats(st: AppState = State) -> dict:
    s = st.settings.get()
    names = list(s.player_names) + [n for n in (s.chesscom_username, s.lichess_username) if n and n not in s.player_names]
    out = compute_stats(st.repos, names)
    out["sessions"] = st.repos.sessions.summary()
    return out


@router.get("/samples/pgn")
def sample_pgns(st: AppState = State) -> dict:
    """Bundled sample games (offline/historical) that the user can import with one click."""
    folder = st.config.resources_dir / "samples"
    out = []
    for path in sorted(folder.glob("*.pgn")) if folder.is_dir() else []:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if len(text) <= 200_000:
            out.append({"name": path.stem.replace("_", " ").title(), "pgn": text})
    return {"samples": out}
