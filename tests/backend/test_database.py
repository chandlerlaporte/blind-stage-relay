import json

from chessvision.database import Database, Repositories
from chessvision.settings_service import SettingsService


def test_migration_creates_tables(repos):
    names = {r["name"] for r in repos.db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("games", "positions", "moves", "engine_evaluations", "claude_explanations", "analysis_sessions",
              "user_settings", "openings", "game_reviews", "move_classifications", "vision_profiles", "safety_events"):
        assert t in names
    assert repos.db.integrity_ok()


def test_positions_deduplicated(repos):
    a = repos.positions.get_or_create("8/8/8/8/8/8/8/K6k w - -", "8/8/8/8/8/8/8/K6k w - - 0 1")
    b = repos.positions.get_or_create("8/8/8/8/8/8/8/K6k w - -", "8/8/8/8/8/8/8/K6k w - - 5 9")
    assert a == b and repos.positions.count() == 1


def test_engine_eval_cache(repos):
    epd, fen = "4k3/8/8/8/8/8/8/4K3 w - -", "4k3/8/8/8/8/8/8/4K3 w - - 0 1"
    assert repos.evals.get(epd, "cfg") is None
    repos.evals.put(epd=epd, fen=fen, config_hash="cfg", engine_name="sf", depth=10, multipv=1, score_cp=0, mate=None, best_move_uci=None, result={"x": 1})
    repos.evals.put(epd=epd, fen=fen, config_hash="cfg", engine_name="sf", depth=10, multipv=1, score_cp=5, mate=None, best_move_uci=None, result={"x": 2})
    got = repos.evals.get(epd, "cfg")
    assert got["x"] == 1 and repos.evals.count() == 1  # duplicates are not stored twice


def test_explanation_cache(repos):
    repos.explanations.put(kind="position", subject_hash="h", model="m", prompt_version="v", response={"a": 1},
                           validation={"valid": True}, epd=None, fen=None, input_tokens=1, output_tokens=2)
    got = repos.explanations.get("position", "h", "m", "v")
    assert got["response"] == {"a": 1} and got["validation"]["valid"]
    assert repos.explanations.get("position", "h", "m", "other") is None


def test_settings_persist(tmp_path):
    db = Database(tmp_path / "s.sqlite3")
    svc = SettingsService(Repositories(db))
    svc.update({"preset": "deep", "multipv": 2})
    db.close()
    db2 = Database(tmp_path / "s.sqlite3")
    s = SettingsService(Repositories(db2)).get()
    assert s.preset == "deep" and s.multipv == 2
    db2.close()


def test_settings_validation(repos):
    import pytest
    from pydantic import ValidationError

    svc = SettingsService(repos)
    with pytest.raises(ValueError):
        svc.update({"no_such_key": 1})
    with pytest.raises(ValidationError):
        svc.update({"multipv": 99})
    with pytest.raises(ValidationError):
        svc.update({"claude_model": "gpt-4"})
    assert svc.get().multipv == 3


def test_corrupt_setting_is_dropped(repos):
    repos.db.execute("INSERT INTO user_settings(key, value) VALUES('multipv', ?)", (json.dumps(999),))
    s = SettingsService(repos).get()
    assert s.multipv == 3


def test_backup_rotation(tmp_path):
    db = Database(tmp_path / "b.sqlite3")
    bdir = tmp_path / "backups"
    for _ in range(3):
        assert db.rotate_backup(bdir, keep=2) is not None
    assert len(list(bdir.glob("*.sqlite3"))) <= 2
    assert db.last_backup_age_hours(bdir) < 1
    db.close()


def test_safety_events_bounded(repos):
    for i in range(5):
        repos.safety_events.log("blocked", "live_game_lockout", "screen", f"t{i}")
    ev = repos.safety_events.recent(3)
    assert len(ev) == 3 and ev[0]["detail"] == "t4"
