import pytest

from chessvision.analysis.classification import classify, move_accuracy

BASE = dict(played_is_best=False, second_best_gap=None, sacrifice_points=0, win_after_for_mover=50.0,
            win_before_for_mover=50.0, in_book=False, best_is_forcing_tactic=False, best_vs_played_gap=0.0)


@pytest.mark.parametrize("loss,cat", [(35, "blunder"), (30, "blunder"), (25, "mistake"), (12, "inaccuracy"), (5, "good")])
def test_thresholds(loss, cat):
    assert classify(**{**BASE, "win_loss": loss})[0] == cat


def test_book_moves_are_never_judged():
    assert classify(**{**BASE, "win_loss": 50, "in_book": True}) == ("book", False)


def test_missed_tactic_needs_forcing_best_line():
    assert classify(**{**BASE, "win_loss": 25, "best_is_forcing_tactic": True, "best_vs_played_gap": 25}) == ("mistake", True)
    assert classify(**{**BASE, "win_loss": 25, "best_is_forcing_tactic": False, "best_vs_played_gap": 25}) == ("mistake", False)


def test_brilliant_requires_sound_sacrifice():
    kw = {**BASE, "win_loss": 0.5, "played_is_best": True, "sacrifice_points": 3, "win_after_for_mover": 70, "win_before_for_mover": 60}
    assert classify(**kw)[0] == "brilliant"
    assert classify(**{**kw, "win_before_for_mover": 99})[0] != "brilliant"  # already winning: not brilliant
    assert classify(**{**kw, "win_after_for_mover": 40})[0] != "brilliant"  # unsound
    assert classify(**{**kw, "sacrifice_points": 1})[0] != "brilliant"


def test_only_move_is_strong():
    assert classify(**{**BASE, "win_loss": 0, "played_is_best": True, "second_best_gap": 15})[0] == "strong"
    assert classify(**{**BASE, "win_loss": 0, "played_is_best": True, "second_best_gap": 3})[0] == "best"


def test_accuracy_curve():
    assert move_accuracy(0) == pytest.approx(100.0, abs=0.01)
    assert 50 < move_accuracy(10) < 70
    assert move_accuracy(100) == 0.0


def test_stats_empty_database(repos):
    from chessvision.analysis.stats import compute_stats

    s = compute_stats(repos, [])
    assert s["games_analyzed"] == 0 and s["average_accuracy"] is None
