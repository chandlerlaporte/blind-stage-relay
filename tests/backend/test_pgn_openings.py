import chess
import pytest
from conftest import sample_pgn

from chessvision.chesscore.pgn_io import PgnError, parse_pgn
from chessvision.openings import OpeningBook


@pytest.mark.parametrize("name,plies,result", [("opera_game", 33, "1-0"), ("immortal_game", 45, "1-0"), ("practice_trap", 14, "0-1")])
def test_parse_samples(name, plies, result):
    g = parse_pgn(sample_pgn(name))[0]
    assert len(g["moves"]) == plies and g["result"] == result and not g["errors"]
    b = chess.Board(g["start_fen"])
    for m in g["moves"]:
        assert b.san(chess.Move.from_uci(m["uci"])) == m["san"]
        b.push_uci(m["uci"])
    assert b.is_checkmate()


def test_multiple_games_comments_and_variations():
    games = parse_pgn(sample_pgn("multi_with_comments"))
    assert len(games) == 2
    assert [m["san"] for m in games[0]["moves"]][:4] == ["d4", "d5", "c4", "e6"]  # mainline only


def test_setup_fen_game():
    g = parse_pgn(sample_pgn("from_position"))[0]
    assert g["start_fen"].startswith("6k1/5ppp") and g["moves"][0]["san"] == "Ra8#"


def test_illegal_move_is_reported():
    g = parse_pgn(sample_pgn("illegal_move"))[0]
    assert len(g["moves"]) == 2
    assert g["errors"]


@pytest.mark.parametrize("text", ["", "   ", "this is not chess"])
def test_unusable_pgn(text):
    with pytest.raises(PgnError):
        parse_pgn(text)


def test_size_limit():
    with pytest.raises(PgnError):
        parse_pgn("1. e4 " * 1_000_000)


def test_hash_is_stable_and_distinct():
    a1 = parse_pgn(sample_pgn("opera_game"))[0]["pgn_hash"]
    a2 = parse_pgn(sample_pgn("opera_game").replace("\n", "\r\n"))[0]["pgn_hash"]
    b = parse_pgn(sample_pgn("immortal_game"))[0]["pgn_hash"]
    assert a1 == a2 != b


@pytest.fixture
def book(repos):
    b = OpeningBook(repos)
    assert b.ensure_loaded() > 3000
    return b


def test_identify_by_history(book):
    op = book.identify(chess.Board(), ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"])
    assert op["eco"] == "C50" and op["family"] == "Italian Game"
    assert op["strategic_ideas"] and op["in_book"]
    assert op["continuations"]


def test_identify_exact_position_transposition(book):
    b = chess.Board()
    for san in ["Nf3", "d5", "d4"]:  # transposes to a Queen's pawn line
        b.push_san(san)
    op = book.identify(b)
    assert op is not None and op["eco"].startswith(("A", "D"))


def test_left_book_keeps_last_name(book):
    hist = ["e2e4", "c7c5", "g1f3", "d7d6", "h2h4", "h7h5", "a2a4", "a7a5"]
    op = book.identify(chess.Board(), hist)
    assert op["family"] == "Sicilian Defense" and not op["in_book"] and op["left_book_at_ply"] is not None


def test_no_invented_names_out_of_book(book):
    b = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 0 1")
    assert book.identify(b) is None
