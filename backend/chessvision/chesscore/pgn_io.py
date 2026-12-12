"""PGN import with validation and size limits."""

from __future__ import annotations

import hashlib
import io

import chess
import chess.pgn

from .position import position_key, side_name

MAX_PGN_BYTES = 5_000_000
MAX_GAMES = 500
MAX_PLIES = 1200
HEADER_KEYS = ("Event", "Site", "Date", "Round", "White", "Black", "Result", "WhiteElo", "BlackElo", "ECO", "Opening", "TimeControl", "Termination")


class PgnError(ValueError):
    pass


def parse_pgn(text: str) -> list[dict]:
    """Parse all games in ``text``. Raises PgnError when nothing usable is found."""
    if not isinstance(text, str) or not text.strip():
        raise PgnError("The PGN is empty.")
    if len(text.encode("utf-8", "ignore")) > MAX_PGN_BYTES:
        raise PgnError("The PGN file is larger than 5 MB.")
    stream = io.StringIO(text.replace("\r\n", "\n"))
    games: list[dict] = []
    while len(games) < MAX_GAMES:
        try:
            game = chess.pgn.read_game(stream)
        except Exception as exc:  # python-chess raises various errors on garbage
            raise PgnError(f"Could not read PGN: {exc}") from exc
        if game is None:
            break
        parsed = _convert(game)
        if parsed is not None:
            games.append(parsed)
    if not games:
        raise PgnError("No games with legal moves were found in the PGN.")
    return games


def _convert(game: chess.pgn.Game) -> dict | None:
    headers = {k: game.headers.get(k) for k in HEADER_KEYS if game.headers.get(k) not in (None, "", "?")}
    errors = [str(e) for e in game.errors]
    try:
        board = game.board()
    except ValueError as exc:
        errors.append(f"Invalid starting FEN: {exc}")
        return None
    start_fen = board.fen()
    moves = []
    for ply, mv in enumerate(game.mainline_moves(), start=1):
        if ply > MAX_PLIES:
            errors.append("Game truncated at 1200 plies.")
            break
        if mv not in board.legal_moves:
            errors.append(f"Illegal move at ply {ply}: {mv.uci()}")
            break
        fen_before, epd_before = board.fen(), position_key(board)
        san = board.san(mv)
        color = side_name(board.turn)
        board.push(mv)
        moves.append(
            {
                "ply": ply,
                "san": san,
                "uci": mv.uci(),
                "color": color,
                "fen_before": fen_before,
                "epd_before": epd_before,
                "fen_after": board.fen(),
                "epd_after": position_key(board),
            }
        )
    if not moves:
        return None  # nothing to replay or review
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
    pgn_text = game.accept(exporter)
    digest = hashlib.sha256()
    digest.update(start_fen.encode())
    for k in ("White", "Black", "Date", "Event", "Round", "Result"):
        digest.update(f"|{k}={headers.get(k, '')}".encode())
    digest.update(" ".join(m["uci"] for m in moves).encode())
    return {
        "headers": headers,
        "start_fen": start_fen,
        "moves": moves,
        "pgn": pgn_text,
        "pgn_hash": digest.hexdigest(),
        "errors": errors,
        "result": headers.get("Result", "*"),
    }
