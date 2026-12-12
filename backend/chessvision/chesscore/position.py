"""FEN parsing, validation and normalisation built on python-chess."""

from __future__ import annotations

from dataclasses import dataclass, field

import chess

_STATUS_MESSAGES: list[tuple[int, str, str]] = [
    (chess.STATUS_NO_WHITE_KING, "no_white_king", "White has no king."),
    (chess.STATUS_NO_BLACK_KING, "no_black_king", "Black has no king."),
    (chess.STATUS_TOO_MANY_KINGS, "too_many_kings", "A side has more than one king."),
    (chess.STATUS_TOO_MANY_WHITE_PAWNS, "too_many_white_pawns", "White has more than 8 pawns."),
    (chess.STATUS_TOO_MANY_BLACK_PAWNS, "too_many_black_pawns", "Black has more than 8 pawns."),
    (chess.STATUS_PAWNS_ON_BACKRANK, "pawns_on_backrank", "Pawns cannot stand on the first or eighth rank."),
    (chess.STATUS_TOO_MANY_WHITE_PIECES, "too_many_white_pieces", "White has more than 16 pieces."),
    (chess.STATUS_TOO_MANY_BLACK_PIECES, "too_many_black_pieces", "Black has more than 16 pieces."),
    (chess.STATUS_BAD_CASTLING_RIGHTS, "bad_castling_rights", "Castling rights do not match king/rook placement."),
    (chess.STATUS_INVALID_EP_SQUARE, "invalid_ep_square", "The en-passant square is not valid."),
    (chess.STATUS_OPPOSITE_CHECK, "opposite_check", "The side not to move is in check."),
    (chess.STATUS_EMPTY, "empty_board", "The board is empty."),
    (chess.STATUS_RACE_CHECK, "race_check", "Both kings are in check."),
    (chess.STATUS_RACE_OVER, "race_over", "Invalid race position."),
    (chess.STATUS_RACE_MATERIAL, "race_material", "Invalid race material."),
    (chess.STATUS_TOO_MANY_CHECKERS, "too_many_checkers", "Too many pieces give check."),
    (chess.STATUS_IMPOSSIBLE_CHECK, "impossible_check", "The checking configuration is impossible."),
]

# Problems we can fix automatically without changing the position on the board.
_REPAIRABLE = chess.STATUS_BAD_CASTLING_RIGHTS | chess.STATUS_INVALID_EP_SQUARE


class PositionError(ValueError):
    def __init__(self, code: str, message: str, errors: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.errors = errors or [{"code": code, "message": message}]


@dataclass
class ValidationResult:
    valid: bool
    fen: str | None
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    repaired: bool = False

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "fen": self.fen,
            "errors": self.errors,
            "warnings": self.warnings,
            "repaired": self.repaired,
        }


def _status_errors(status: int) -> list[dict]:
    out = []
    for flag, code, msg in _STATUS_MESSAGES:
        if status & flag:
            out.append({"code": code, "message": msg})
    return out


def validate_fen(fen: str, repair: bool = True) -> ValidationResult:
    """Validate a FEN. Castling/en-passant inconsistencies are repaired when allowed."""
    if not isinstance(fen, str) or not fen.strip():
        return ValidationResult(False, None, [{"code": "empty", "message": "No FEN supplied."}])
    fen = " ".join(fen.strip().split())
    if len(fen) > 100:
        return ValidationResult(False, None, [{"code": "too_long", "message": "FEN is too long."}])
    parts = fen.split(" ")
    if len(parts) == 1:
        # Allow bare piece placement; assume white to move.
        fen = f"{parts[0]} w - - 0 1"
    elif len(parts) < 6:
        defaults = ["w", "-", "-", "0", "1"]
        fen = " ".join(parts + defaults[len(parts) - 1 :])
    try:
        board = chess.Board(fen)
    except ValueError as exc:
        return ValidationResult(False, None, [{"code": "invalid_fen", "message": f"Malformed FEN: {exc}"}])

    warnings: list[dict] = []
    repaired = False
    status = board.status()
    if status & _REPAIRABLE and repair:
        if status & chess.STATUS_BAD_CASTLING_RIGHTS:
            board.castling_rights = board.clean_castling_rights()
            warnings.append({"code": "castling_repaired", "message": "Impossible castling rights were removed."})
        if status & chess.STATUS_INVALID_EP_SQUARE:
            board.ep_square = None
            warnings.append({"code": "ep_repaired", "message": "Invalid en-passant square was removed."})
        repaired = True
        status = board.status()

    if status != chess.STATUS_VALID:
        return ValidationResult(False, board.fen(), _status_errors(status), warnings, repaired)
    return ValidationResult(True, board.fen(), [], warnings, repaired)


def parse_fen(fen: str, repair: bool = True) -> chess.Board:
    result = validate_fen(fen, repair=repair)
    if not result.valid or result.fen is None:
        first = result.errors[0] if result.errors else {"code": "invalid", "message": "Invalid position."}
        raise PositionError(first["code"], first["message"], result.errors)
    return chess.Board(result.fen)


def position_key(board: chess.Board) -> str:
    """Identity of a position for caching: placement, side, castling, legal ep square."""
    return board.epd(en_passant="legal")


def infer_castling(board: chess.Board) -> chess.Board:
    """Grant castling rights wherever king and rook stand on their original squares.

    Used for positions read from the screen, where castling history is unknown.
    This is an assumption that is reported to the user.
    """
    b = board.copy(stack=False)
    rights = chess.BB_EMPTY
    if b.piece_at(chess.E1) == chess.Piece(chess.KING, chess.WHITE):
        if b.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
            rights |= chess.BB_H1
        if b.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
            rights |= chess.BB_A1
    if b.piece_at(chess.E8) == chess.Piece(chess.KING, chess.BLACK):
        if b.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
            rights |= chess.BB_H8
        if b.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
            rights |= chess.BB_A8
    b.castling_rights = rights
    return b


def game_state(board: chess.Board) -> dict:
    outcome = board.outcome(claim_draw=False)
    return {
        "is_check": board.is_check(),
        "is_checkmate": board.is_checkmate(),
        "is_stalemate": board.is_stalemate(),
        "is_insufficient_material": board.is_insufficient_material(),
        "is_game_over": outcome is not None,
        "result": outcome.result() if outcome else None,
        "termination": outcome.termination.name.lower() if outcome else None,
        "legal_move_count": board.legal_moves.count(),
    }


def side_name(color: chess.Color) -> str:
    return "white" if color == chess.WHITE else "black"
