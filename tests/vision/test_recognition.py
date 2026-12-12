import os

import chess
import numpy as np
import pytest
from conftest import RESOURCES

from chessvision.vision.board_detect import detect_board
from chessvision.vision.change import FrameChangeDetector
from chessvision.vision.recognizer import Recognizer, infer_orientation
from chessvision.vision.service import VisionError, decode_data_url, decode_image, encode_png
from chessvision.vision.synthetic import THEMES, bundled_font, embed_in_screenshot, render_board
from chessvision.vision.templates import TemplateBank, generic_bank

FENS = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "r2q1rk1/pp2bppp/2n1pn2/3p4/2PP4/2N1PN2/PP3PPP/R2QKB1R w KQ - 0 9",
    "8/5pk1/6p1/8/3R4/6P1/5PK1/8 w - - 0 40",
]
SERIF = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"


@pytest.fixture(scope="module")
def generic():
    fonts = [bundled_font(RESOURCES)]
    return generic_bank(fonts)


def test_detects_board_in_screenshot_various_themes():
    for i, theme in enumerate(["green", "brown", "blue", "gray"]):
        size = [480, 360, 300, 520][i]
        board = render_board(FENS[1], size, theme)
        shot = embed_in_screenshot(board, canvas=(1280, 800), offset=(150 + 40 * i, 100 + 20 * i), dark_ui=i % 2 == 0)
        loc = detect_board(shot)
        assert loc is not None, theme
        assert abs(loc.x - (150 + 40 * i)) <= size / 32 and abs(loc.y - (100 + 20 * i)) <= size / 32
        assert abs(loc.size - size) <= size / 16


def test_no_board_found_in_plain_screenshot():
    blank = np.full((600, 800, 3), 60, np.uint8)
    assert detect_board(blank) is None
    res = Recognizer(generic_bank([bundled_font(RESOURCES)])).recognize(blank)
    assert res["status"] == "no_board"


@pytest.mark.parametrize("fen", FENS)
@pytest.mark.parametrize("theme", ["green", "brown", "purple"])
def test_fen_generation_same_font(generic, fen, theme):
    img = render_board(fen, 448, theme)
    res = Recognizer(generic).recognize(img, "white")
    assert res["board_fen"] == chess.Board(fen).board_fen()
    assert res["validation"]["valid"]
    assert chess.Board(res["fen"]).is_valid()


@pytest.mark.parametrize("fen", FENS[:3])
def test_orientation_inference_flipped(generic, fen):
    img = render_board(fen, 448, "green", flipped=True)
    res = Recognizer(generic).recognize(img, "auto")
    assert res["orientation"] == "black"
    assert res["board_fen"] == chess.Board(fen).board_fen()


def test_infer_orientation_from_grid():
    grid = [list(r) for r in ["rnbqkbnr", "pppppppp", "........", "........", "........", "........", "PPPPPPPP", "RNBQKBNR"]]
    flipped, conf = infer_orientation([[c if c != "." else None for c in row] for row in grid])
    assert flipped is False and conf > 0.5


def test_side_to_move_from_last_move_highlight(generic):
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    img = render_board(fen, 448, "green", highlight=("e2", "e4"))
    res = Recognizer(generic).recognize(img, "white")
    assert res["side_to_move"] == "black" and res["turn_source"] == "highlight"


def test_calibration_profile_roundtrip(generic):
    img = render_board(chess.STARTING_FEN, 448, "brown", font_path=SERIF if os.path.exists(SERIF) else None)
    rec = Recognizer(generic)
    bank, info = rec.calibrate(img)
    assert info["self_check"] and not info["flipped"] and len(bank.templates) >= 12
    bank2 = TemplateBank.from_bytes(bank.to_bytes())
    target = render_board(FENS[2], 448, "brown", font_path=SERIF if os.path.exists(SERIF) else None)
    res = Recognizer(generic, bank2).recognize(target, "white")
    assert res["board_fen"] == chess.Board(FENS[2]).board_fen()
    assert res["templates"] == "calibrated"


def test_calibration_requires_start_position(generic):
    with pytest.raises(ValueError):
        Recognizer(generic).calibrate(render_board(FENS[3], 448))


def test_calibration_detects_black_at_bottom(generic):
    _bank, info = Recognizer(generic).calibrate(render_board(chess.STARTING_FEN, 448, "green", flipped=True))
    assert info["flipped"] and info["self_check"]


@pytest.mark.skipif(not os.path.exists(SERIF), reason="FreeSerif font not installed")
def test_unseen_piece_style_reads_or_flags_low_confidence(generic):
    """A piece set the generic bank has never seen must be read correctly or flagged."""
    for fen in FENS:
        img = render_board(fen, 448, "blue", font_path=SERIF)
        res = Recognizer(generic).recognize(img, "white")
        correct = res["board_fen"] == chess.Board(fen).board_fen()
        assert correct or res["confidence"] < 0.75, (fen, res["board_fen"], res["confidence"])


def test_illegal_board_is_never_reported_ok(generic):
    """A drawn position with no black king must come back as 'invalid' with errors, not as a FEN to analyse."""
    res = Recognizer(generic).recognize(render_board("4k3/8/8/8/8/8/8/4K3 w - - 0 1", 448), "white")
    assert res["status"] == "ok" and res["validation"]["valid"]
    img = render_board("4k3/8/8/8/8/8/8/4K3 w - - 0 1", 448)
    # Paint over the black king's square (e8) so the board has only one king.
    sq = 448 // 8
    img[0:sq, 4 * sq:5 * sq] = img[0:sq, 2 * sq:3 * sq]
    res = Recognizer(generic).recognize(img, "white")
    assert res["status"] == "invalid"
    assert not res["validation"]["valid"] and res["validation"]["errors"]


def test_change_detector_states():
    a = render_board(FENS[0], 400)
    b = render_board(FENS[1], 400)
    d = FrameChangeDetector(stable_frames=2)
    assert d.update(a) == "changing"
    assert d.update(a) == "settled"
    assert d.update(a) == "unchanged"
    assert d.update(b) == "changing"
    assert d.update(b) == "settled"
    assert d.update(b) == "unchanged"


def test_image_decoding_limits():
    png = encode_png(render_board(FENS[0], 200))
    assert decode_image(png).shape == (200, 200, 3)
    import base64

    assert decode_data_url("data:image/png;base64," + base64.b64encode(png).decode()).shape[0] == 200
    with pytest.raises(VisionError):
        decode_image(b"not an image at all")
    with pytest.raises(VisionError):
        decode_image(b"")
    with pytest.raises(VisionError):
        decode_data_url("data:image/png;base64,@@@@")


def test_themes_available():
    assert {"green", "brown", "blue", "gray"} <= set(THEMES)
