import chess
import pytest

from chessvision.chesscore.features import material, position_breakdown
from chessvision.chesscore.notation import format_eval, numbered_line, win_probability
from chessvision.chesscore.position import PositionError, game_state, infer_castling, parse_fen, position_key, validate_fen
from chessvision.chesscore.tactics import hanging_pieces, move_motifs, pins_and_skewers, tactical_report


def test_valid_fen_roundtrip(sample_positions):
    for p in sample_positions:
        r = validate_fen(p["fen"])
        assert r.valid, p
        assert chess.Board(r.fen).board_fen() == chess.Board(p["fen"]).board_fen()


@pytest.mark.parametrize(
    "fen,code",
    [
        ("8/8/8/8/8/8/8/8 w - - 0 1", "no_white_king"),
        ("4k3/8/8/8/8/8/8/4KK2 w - - 0 1", "too_many_kings"),
        ("P3k3/8/8/8/8/8/8/4K3 w - - 0 1", "pawns_on_backrank"),
        ("4k3/8/8/8/8/8/8/R3K2R b KQ - 0 1", None),  # valid
        ("4k3/4Q3/8/8/8/8/8/4K3 w - - 0 1", "opposite_check"),
        ("not a fen", "invalid_fen"),
        ("", "empty"),
    ],
)
def test_invalid_positions(fen, code):
    r = validate_fen(fen)
    if code is None:
        assert r.valid
    else:
        assert not r.valid
        assert code in [e["code"] for e in r.errors]


def test_castling_and_ep_repair():
    r = validate_fen("4k3/8/8/8/8/8/8/4K3 w KQkq e3 0 1")
    assert r.valid and r.repaired
    assert r.fen.split()[2] == "-" and r.fen.split()[3] == "-"
    assert {w["code"] for w in r.warnings} == {"castling_repaired", "ep_repaired"}


def test_bare_placement_defaults_to_white():
    r = validate_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")
    assert r.valid and r.fen.split()[1] == "w"


def test_parse_fen_raises_position_error():
    with pytest.raises(PositionError) as exc:
        parse_fen("8/8/8/8/8/8/8/8 w - - 0 1")
    assert exc.value.code == "no_white_king"


def test_position_key_ignores_counters_and_illegal_ep():
    a = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2")
    b = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 5 9")
    assert position_key(a) == position_key(b)


def test_infer_castling():
    b = infer_castling(chess.Board("r3k2r/8/8/8/8/8/8/R3K1R1 w - - 0 1"))
    assert b.has_queenside_castling_rights(chess.WHITE)
    assert not b.has_kingside_castling_rights(chess.WHITE)
    assert b.has_kingside_castling_rights(chess.BLACK) and b.has_queenside_castling_rights(chess.BLACK)


def test_game_state_terminal():
    mate = chess.Board("R5k1/5ppp/8/8/8/8/5PPP/6K1 b - - 1 1")
    st = game_state(mate)
    assert st["is_checkmate"] and st["result"] == "1-0"
    stale = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert game_state(stale)["is_stalemate"]


def test_san_and_notation():
    b = chess.Board()
    assert numbered_line(b, ["e4", "e5", "Nf3"]) == "1. e4 e5 2. Nf3"
    assert format_eval(35, None) == "+0.35"
    assert format_eval(None, -3) == "-#3"
    assert win_probability(0, None) == pytest.approx(50.0)
    assert win_probability(None, 2) == 100.0
    assert win_probability(300, None) > 70


def test_material_and_breakdown():
    b = chess.Board("4k3/8/8/8/8/8/8/3QK3 w - - 0 1")
    m = material(b)
    assert m["balance"] == 9 and m["counts"]["white"]["queen"] == 1
    bd = position_breakdown(chess.Board())
    for key in ("material", "king_safety", "piece_activity", "pawn_structure", "center_control"):
        assert key in bd


def test_hanging_piece_detection():
    b = chess.Board("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1")
    hang = hanging_pieces(b, chess.BLACK)
    assert hang and hang[0]["square"] == "d5" and hang[0]["reason"] == "undefended"


def test_fork_motif():
    b = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    motifs = move_motifs(b, chess.Move.from_uci("b5c7"))
    types = {m["type"] for m in motifs}
    assert "fork" in types and "check" in types


def test_checkmate_motif():
    b = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    assert any(m["type"] == "checkmate" for m in move_motifs(b, chess.Move.from_uci("a1a8")))


def test_pin_detection():
    assert not pins_and_skewers(chess.Board())["pins"]
    b = chess.Board("4k3/4n3/8/8/8/8/8/4RK2 w - - 0 1")  # knight pinned to king by rook
    pins = pins_and_skewers(b)["pins"]
    assert pins and "e7" in str(pins[0])


def test_tactical_report_shape():
    rep = tactical_report(chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"))
    assert {"hanging", "pins"} <= set(rep) or "pins" in rep
