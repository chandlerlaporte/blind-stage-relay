"""Data-access objects. All SQL lives here; services never write SQL directly."""

from __future__ import annotations

import json
from typing import Any, Iterable

from .db import Database, dumps


class SettingsRepo:
    def __init__(self, db: Database):
        self.db = db

    def get_all(self) -> dict[str, Any]:
        return {r["key"]: json.loads(r["value"]) for r in self.db.fetchall("SELECT key, value FROM user_settings")}

    def set_many(self, values: dict[str, Any]) -> None:
        with self.db.transaction() as c:
            for k, v in values.items():
                c.execute(
                    "INSERT INTO user_settings(key, value, updated_at) VALUES(?, ?, datetime('now')) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                    (k, dumps(v)),
                )


class PositionRepo:
    def __init__(self, db: Database):
        self.db = db

    def get_or_create(self, epd: str, fen: str) -> int:
        self.db.execute("INSERT OR IGNORE INTO positions(epd, fen) VALUES(?, ?)", (epd, fen))
        row = self.db.fetchone("SELECT id FROM positions WHERE epd = ?", (epd,))
        assert row is not None
        return int(row["id"])

    def count(self) -> int:
        return int(self.db.fetchone("SELECT COUNT(*) AS n FROM positions")["n"])


class EngineEvalRepo:
    def __init__(self, db: Database, positions: PositionRepo):
        self.db = db
        self.positions = positions

    def get(self, epd: str, config_hash: str) -> dict | None:
        row = self.db.fetchone(
            "SELECT e.result_json FROM engine_evaluations e JOIN positions p ON p.id = e.position_id "
            "WHERE p.epd = ? AND e.config_hash = ?",
            (epd, config_hash),
        )
        return json.loads(row["result_json"]) if row else None

    def put(
        self,
        *,
        epd: str,
        fen: str,
        config_hash: str,
        engine_name: str,
        depth: int,
        multipv: int,
        score_cp: int | None,
        mate: int | None,
        best_move_uci: str | None,
        result: dict,
    ) -> None:
        pid = self.positions.get_or_create(epd, fen)
        # ON CONFLICT DO NOTHING: identical position + configuration is never duplicated.
        self.db.execute(
            "INSERT INTO engine_evaluations(position_id, config_hash, engine_name, depth, multipv, "
            "score_cp, mate, best_move_uci, result_json) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(position_id, config_hash) DO NOTHING",
            (pid, config_hash, engine_name, depth, multipv, score_cp, mate, best_move_uci, dumps(result)),
        )

    def count(self) -> int:
        return int(self.db.fetchone("SELECT COUNT(*) AS n FROM engine_evaluations")["n"])


class ExplanationRepo:
    def __init__(self, db: Database, positions: PositionRepo):
        self.db = db
        self.positions = positions

    def get(self, kind: str, subject_hash: str, model: str, prompt_version: str) -> dict | None:
        row = self.db.fetchone(
            "SELECT response_json, validation_json, created_at FROM claude_explanations "
            "WHERE kind=? AND subject_hash=? AND model=? AND prompt_version=?",
            (kind, subject_hash, model, prompt_version),
        )
        if not row:
            return None
        return {
            "response": json.loads(row["response_json"]),
            "validation": json.loads(row["validation_json"]),
            "created_at": row["created_at"],
        }

    def put(
        self,
        *,
        kind: str,
        subject_hash: str,
        model: str,
        prompt_version: str,
        response: dict,
        validation: dict,
        epd: str | None = None,
        fen: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        pid = self.positions.get_or_create(epd, fen) if epd and fen else None
        self.db.execute(
            "INSERT INTO claude_explanations(position_id, kind, subject_hash, model, prompt_version, "
            "response_json, validation_json, input_tokens, output_tokens) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(kind, subject_hash, model, prompt_version) DO UPDATE SET "
            "response_json=excluded.response_json, validation_json=excluded.validation_json",
            (pid, kind, subject_hash, model, prompt_version, dumps(response), dumps(validation), input_tokens, output_tokens),
        )

    def count(self) -> int:
        return int(self.db.fetchone("SELECT COUNT(*) AS n FROM claude_explanations")["n"])


class GameRepo:
    def __init__(self, db: Database, positions: PositionRepo):
        self.db = db
        self.positions = positions

    def find_by_hash(self, pgn_hash: str) -> int | None:
        row = self.db.fetchone("SELECT id FROM games WHERE pgn_hash = ?", (pgn_hash,))
        return int(row["id"]) if row else None

    def insert(self, *, pgn_hash: str, pgn: str, headers: dict, moves: list[dict], source: str = "pgn") -> int:
        """Insert a game with its moves. ``moves`` items: ply, san, uci, color, epd/fen before+after."""
        existing = self.find_by_hash(pgn_hash)
        if existing is not None:
            return existing
        pos_ids: dict[str, int] = {}
        for m in moves:
            for k in ("before", "after"):
                epd, fen = m[f"epd_{k}"], m[f"fen_{k}"]
                if epd not in pos_ids:
                    pos_ids[epd] = self.positions.get_or_create(epd, fen)
        with self.db.transaction() as c:
            cur = c.execute(
                "INSERT INTO games(pgn_hash, pgn, white, black, result, event, site, date, white_elo, black_elo, "
                "eco, opening_name, source, ply_count) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    pgn_hash,
                    pgn,
                    headers.get("White"),
                    headers.get("Black"),
                    headers.get("Result"),
                    headers.get("Event"),
                    headers.get("Site"),
                    headers.get("Date"),
                    _int_or_none(headers.get("WhiteElo")),
                    _int_or_none(headers.get("BlackElo")),
                    headers.get("ECO"),
                    headers.get("Opening"),
                    source,
                    len(moves),
                ),
            )
            gid = int(cur.lastrowid)
            c.executemany(
                "INSERT INTO moves(game_id, ply, san, uci, color, position_before_id, position_after_id) "
                "VALUES(?,?,?,?,?,?,?)",
                [
                    (gid, m["ply"], m["san"], m["uci"], m["color"], pos_ids[m["epd_before"]], pos_ids[m["epd_after"]])
                    for m in moves
                ],
            )
        return gid

    def update_opening(self, game_id: int, eco: str | None, name: str | None) -> None:
        self.db.execute(
            "UPDATE games SET eco = COALESCE(eco, ?), opening_name = COALESCE(opening_name, ?) WHERE id = ?",
            (eco, name, game_id),
        )

    def list(self, limit: int = 200) -> list[dict]:
        rows = self.db.fetchall(
            "SELECT g.id, g.white, g.black, g.result, g.event, g.date, g.eco, g.opening_name, g.ply_count, "
            "g.imported_at, (SELECT COUNT(*) FROM game_reviews r WHERE r.game_id = g.id AND r.status='complete') "
            "AS reviews FROM games g ORDER BY g.imported_at DESC, g.id DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    def get(self, game_id: int) -> dict | None:
        row = self.db.fetchone("SELECT * FROM games WHERE id = ?", (game_id,))
        return dict(row) if row else None

    def delete(self, game_id: int) -> bool:
        return self.db.execute("DELETE FROM games WHERE id = ?", (game_id,)).rowcount > 0

    def count(self) -> int:
        return int(self.db.fetchone("SELECT COUNT(*) AS n FROM games")["n"])


class ReviewRepo:
    def __init__(self, db: Database):
        self.db = db

    def get(self, game_id: int, config_hash: str | None = None) -> dict | None:
        if config_hash:
            row = self.db.fetchone(
                "SELECT * FROM game_reviews WHERE game_id=? AND config_hash=? AND status='complete'",
                (game_id, config_hash),
            )
        else:
            row = self.db.fetchone(
                "SELECT * FROM game_reviews WHERE game_id=? AND status='complete' ORDER BY created_at DESC, id DESC",
                (game_id,),
            )
        if not row:
            return None
        d = dict(row)
        d["review"] = json.loads(d.pop("review_json"))
        return d

    def put(self, *, game_id: int, config_hash: str, review: dict, classifications: Iterable[dict]) -> int:
        with self.db.transaction() as c:
            c.execute("DELETE FROM game_reviews WHERE game_id=? AND config_hash=?", (game_id, config_hash))
            cur = c.execute(
                "INSERT INTO game_reviews(game_id, config_hash, status, white_accuracy, black_accuracy, white_acpl, "
                "black_acpl, review_json) VALUES(?,?,?,?,?,?,?,?)",
                (
                    game_id,
                    config_hash,
                    "complete",
                    review["summary"]["white"]["accuracy"],
                    review["summary"]["black"]["accuracy"],
                    review["summary"]["white"]["acpl"],
                    review["summary"]["black"]["acpl"],
                    dumps(review),
                ),
            )
            rid = int(cur.lastrowid)
            c.executemany(
                "INSERT OR IGNORE INTO move_classifications(review_id, ply, color, category, win_loss, motif) "
                "VALUES(?,?,?,?,?,?)",
                [(rid, m["ply"], m["color"], m["category"], m["win_loss"], m.get("motif")) for m in classifications],
            )
        return rid

    def all_complete(self) -> list[dict]:
        rows = self.db.fetchall(
            "SELECT r.id, r.game_id, r.white_accuracy, r.black_accuracy, r.white_acpl, r.black_acpl, r.created_at, "
            "g.white, g.black, g.result, g.eco, g.opening_name, g.date FROM game_reviews r JOIN games g "
            "ON g.id = r.game_id WHERE r.status='complete' AND r.id IN "
            "(SELECT MAX(id) FROM game_reviews WHERE status='complete' GROUP BY game_id) ORDER BY r.created_at, r.id"
        )
        return [dict(r) for r in rows]

    def classifications(self, review_ids: list[int]) -> list[dict]:
        if not review_ids:
            return []
        marks = ",".join("?" for _ in review_ids)
        rows = self.db.fetchall(
            f"SELECT review_id, ply, color, category, win_loss, motif FROM move_classifications "
            f"WHERE review_id IN ({marks})",
            tuple(review_ids),
        )
        return [dict(r) for r in rows]


class SessionRepo:
    def __init__(self, db: Database, positions: PositionRepo):
        self.db = db
        self.positions = positions

    def start(self, kind: str, source: str) -> int:
        return int(self.db.execute("INSERT INTO analysis_sessions(kind, source) VALUES(?,?)", (kind, source)).lastrowid)

    def add_position(self, session_id: int, epd: str, fen: str) -> None:
        pid = self.positions.get_or_create(epd, fen)
        cur = self.db.execute(
            "INSERT OR IGNORE INTO session_positions(session_id, position_id) VALUES(?,?)", (session_id, pid)
        )
        if cur.rowcount:
            self.db.execute(
                "UPDATE analysis_sessions SET positions_analyzed = positions_analyzed + 1 WHERE id=?", (session_id,)
            )

    def end(self, session_id: int) -> None:
        self.db.execute("UPDATE analysis_sessions SET ended_at = datetime('now') WHERE id=?", (session_id,))

    def summary(self) -> dict:
        row = self.db.fetchone(
            "SELECT COUNT(*) AS sessions, COALESCE(SUM(positions_analyzed),0) AS positions FROM analysis_sessions"
        )
        return dict(row)


class OpeningRepo:
    def __init__(self, db: Database):
        self.db = db

    def count(self) -> int:
        return int(self.db.fetchone("SELECT COUNT(*) AS n FROM openings")["n"])

    def replace_all(self, rows: list[tuple[str, str, str, str, str, int]]) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM openings")
            c.executemany("INSERT INTO openings(eco, name, pgn, uci, epd, ply_count) VALUES(?,?,?,?,?,?)", rows)

    def by_epd(self, epd: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.fetchall(
                "SELECT eco, name, pgn, uci, ply_count FROM openings WHERE epd=? ORDER BY ply_count, LENGTH(name)",
                (epd,),
            )
        ]

    def continuations(self, uci_prefix: str, ply_count: int, limit: int = 400) -> list[dict]:
        """Named lines that extend the given move sequence (space-separated UCI)."""
        prefix = (uci_prefix + " ") if uci_prefix else ""
        rows = self.db.fetchall(
            "SELECT eco, name, uci, ply_count FROM openings WHERE uci LIKE ? AND ply_count > ? "
            "ORDER BY ply_count LIMIT ?",
            (prefix.replace("%", "") + "%", ply_count, limit),
        )
        return [dict(r) for r in rows]


class VisionProfileRepo:
    def __init__(self, db: Database):
        self.db = db

    def save(self, name: str, blob: bytes, meta: dict) -> int:
        self.db.execute(
            "INSERT INTO vision_profiles(name, templates, meta_json) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET "
            "templates=excluded.templates, meta_json=excluded.meta_json, created_at=datetime('now')",
            (name, blob, dumps(meta)),
        )
        return int(self.db.fetchone("SELECT id FROM vision_profiles WHERE name=?", (name,))["id"])

    def get(self, profile_id: int) -> dict | None:
        row = self.db.fetchone("SELECT * FROM vision_profiles WHERE id=?", (profile_id,))
        if not row:
            return None
        d = dict(row)
        d["meta"] = json.loads(d.pop("meta_json"))
        return d

    def list(self) -> list[dict]:
        rows = self.db.fetchall("SELECT id, name, meta_json, created_at FROM vision_profiles ORDER BY created_at DESC")
        return [{"id": r["id"], "name": r["name"], "meta": json.loads(r["meta_json"]), "created_at": r["created_at"]} for r in rows]

    def delete(self, profile_id: int) -> bool:
        return self.db.execute("DELETE FROM vision_profiles WHERE id=?", (profile_id,)).rowcount > 0


class SafetyEventRepo:
    def __init__(self, db: Database):
        self.db = db

    def log(self, decision: str, reason_code: str, source: str, detail: str | None = None) -> None:
        self.db.execute(
            "INSERT INTO safety_events(decision, reason_code, source, detail) VALUES(?,?,?,?)",
            (decision, reason_code, source, (detail or "")[:500]),
        )
        # Keep the audit log bounded.
        self.db.execute(
            "DELETE FROM safety_events WHERE id NOT IN (SELECT id FROM safety_events ORDER BY id DESC LIMIT 2000)"
        )

    def recent(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.db.fetchall("SELECT * FROM safety_events ORDER BY id DESC LIMIT ?", (limit,))]


class Repositories:
    """Bundle of all repositories over one database."""

    def __init__(self, db: Database):
        self.db = db
        self.settings = SettingsRepo(db)
        self.positions = PositionRepo(db)
        self.evals = EngineEvalRepo(db, self.positions)
        self.explanations = ExplanationRepo(db, self.positions)
        self.games = GameRepo(db, self.positions)
        self.reviews = ReviewRepo(db)
        self.sessions = SessionRepo(db, self.positions)
        self.openings = OpeningRepo(db)
        self.vision_profiles = VisionProfileRepo(db)
        self.safety_events = SafetyEventRepo(db)


def _int_or_none(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
