import pytest

from chessvision.safety.context import WindowContext, classify_window, is_live_game_window

CHROME = "chrome.exe"


@pytest.mark.parametrize(
    "title,proc,kind",
    [
        # Live / possibly live online games -> blocked
        ("Play Chess Online - Chess.com - Google Chrome", CHROME, "active_game"),
        ("Live Chess - Chess.com", CHROME, "active_game"),
        ("(2:59) Your turn - Chess.com", CHROME, "active_game"),
        ("Magnus vs Hikaru - Chess.com", CHROME, "active_game"),
        ("Blitz (5+0) • lichess.org", "firefox.exe", "active_game"),
        ("Rated Rapid game • lichess.org", "msedge.exe", "active_game"),
        ("Play vs Computer - Chess.com", CHROME, "active_game"),
        ("Daily Chess - Chess.com", CHROME, "active_game"),
        ("Chess.com", "chess.com.exe", "unknown"),
        ("lichess.org Arena tournament", CHROME, "active_game"),
        # Analysis pages -> allowed
        ("Analysis Board - Chess.com - Google Chrome", CHROME, "analysis"),
        ("Game Review - Chess.com", CHROME, "analysis"),
        ("Analysis board • lichess.org", "firefox.exe", "analysis"),
        ("Board editor • lichess.org", "firefox.exe", "analysis"),
        ("Study: Endgames • lichess.org", CHROME, "analysis"),
        # Offline sources -> allowed
        ("ChessBase 17 - Mega Database", "chessbase.exe", "offline"),
        ("position.png - Photos", "photos.exe", "offline"),
        ("Scid vs. PC", "scid.exe", "offline"),
        # Unknown -> blocked (fail-closed)
        ("Chess.com - Google Chrome", CHROME, "unknown"),
        ("Some chess site - Google Chrome", CHROME, "unknown"),
        ("Untitled - Notepad", "notepad.exe", "unknown"),
        ("chess game", None, "unknown"),
    ],
)
def test_classification(title, proc, kind):
    v = classify_window(WindowContext(title, proc))
    assert v.kind == kind, (title, v)
    assert v.allowed == (kind in ("analysis", "offline"))


def test_missing_context_is_blocked():
    for ctx in (None, WindowContext(""), WindowContext("   ")):
        v = classify_window(ctx)
        assert v.kind == "unknown" and not v.allowed and v.reason_code == "context_unavailable"


def test_live_marker_beats_analysis_marker():
    v = classify_window(WindowContext("Live Chess analysis - Chess.com", CHROME))
    assert v.kind == "active_game"


def test_vs_with_analysis_marker_is_analysis():
    v = classify_window(WindowContext("Carlsen vs Nepo - Analysis - Chess.com", CHROME))
    assert v.kind == "analysis"


def test_offline_app_words_do_not_trigger_live_markers():
    assert classify_window(WindowContext("Arena Chess GUI 3.5 - playing engine match", "arena.exe")).kind == "offline"


def test_user_keywords_only_tighten():
    ctx = WindowContext("ChessBase 17 - Club Championship", "chessbase.exe")
    assert classify_window(ctx).allowed
    v = classify_window(ctx, ["club championship"])
    assert v.kind == "active_game" and not v.allowed


def test_guardian_helper():
    assert is_live_game_window(WindowContext("Live Chess - Chess.com", CHROME)) is not None
    assert is_live_game_window(WindowContext("Analysis Board - Chess.com", CHROME)) is None
    assert is_live_game_window(WindowContext("Chess.com - Google Chrome", CHROME)) is None  # unknown but not clearly live
