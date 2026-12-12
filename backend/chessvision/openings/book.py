"""Opening identification from the Lichess chess-openings dataset (CC0).

Only names present in the dataset are ever returned. Positions outside the
dataset produce ``None``.
"""

from __future__ import annotations

import csv
import gzip
import json
import logging
from importlib import resources

import chess

from ..chesscore.position import position_key
from ..database import Repositories

log = logging.getLogger(__name__)


def _data_rows() -> list[tuple[str, str, str, str, str, int]]:
    path = resources.files("chessvision.openings").joinpath("data/openings.tsv.gz")
    with path.open("rb") as raw, gzip.open(raw, "rt", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        return [(r["eco"], r["name"], r["pgn"], r["uci"], r["epd"], int(r["ply_count"])) for r in reader]


def _family_notes() -> dict:
    path = resources.files("chessvision.openings").joinpath("data/family_notes.json")
    data = json.loads(path.read_text("utf-8"))
    data.pop("_about", None)
    return data


class OpeningBook:
    def __init__(self, repos: Repositories):
        self.repos = repos
        self.notes = _family_notes()

    def ensure_loaded(self) -> int:
        rows = _data_rows()
        if self.repos.openings.count() != len(rows):
            self.repos.openings.replace_all(rows)
            log.info("Loaded %d openings into the database", len(rows))
        return len(rows)

    def identify(self, board: chess.Board, history_uci: list[str] | None = None) -> dict | None:
        """Identify the opening of ``board``.

        With a move history from the standard start, the deepest named position
        along the game is used (so the name persists after leaving theory).
        Without history, only an exact position match (transpositions included)
        is accepted.
        """
        match = None
        left_book_at = None
        if history_uci:
            b = chess.Board()
            last_ply = 0
            for ply, u in enumerate(history_uci, start=1):
                try:
                    mv = chess.Move.from_uci(u)
                except ValueError:
                    break
                if mv not in b.legal_moves:
                    break
                b.push(mv)
                rows = self.repos.openings.by_epd(position_key(b))
                if rows:
                    match = max(rows, key=lambda r: r["ply_count"])
                    last_ply = ply
            if match is not None and last_ply < len(history_uci):
                left_book_at = last_ply + 1
        else:
            rows = self.repos.openings.by_epd(position_key(board))
            if rows:
                match = max(rows, key=lambda r: r["ply_count"])
        if match is None:
            return None
        name = match["name"]
        family, _, variation = name.partition(":")
        family = family.strip()
        variation = variation.strip() or None
        notes = self._notes_for(family, variation)
        in_book = left_book_at is None
        return {
            "eco": match["eco"],
            "name": name,
            "family": family,
            "variation": variation,
            "line": match["pgn"],
            "in_book": in_book,
            "left_book_at_ply": left_book_at,
            "continuations": self.continuations(match["uci"], match["ply_count"]) if in_book else [],
            "strategic_ideas": notes["ideas"] if notes else [],
            "tactical_themes": notes["tactical_themes"] if notes else [],
            "notes_source": "curated family notes" if notes else None,
            "source": "lichess-org/chess-openings (CC0)",
        }

    def _notes_for(self, family: str, variation: str | None) -> dict | None:
        if family in self.notes:
            return self.notes[family]
        if variation:
            for key in self.notes:
                if key in variation:
                    return self.notes[key]
        for key in sorted(self.notes, key=len, reverse=True):
            if family.startswith(key):
                return self.notes[key]
        return None

    def continuations(self, uci_line: str, ply_count: int, limit: int = 5) -> list[dict]:
        rows = self.repos.openings.continuations(uci_line, ply_count)
        board = chess.Board()
        for u in uci_line.split():
            board.push_uci(u)
        tally: dict[str, dict] = {}
        for r in rows:
            moves = r["uci"].split()
            if len(moves) <= ply_count:
                continue
            nxt = moves[ply_count]
            entry = tally.setdefault(nxt, {"uci": nxt, "lines": 0, "example": r["name"], "eco": r["eco"], "depth": r["ply_count"]})
            entry["lines"] += 1
            if r["ply_count"] < entry["depth"]:
                entry["example"], entry["eco"], entry["depth"] = r["name"], r["eco"], r["ply_count"]
        out = []
        for e in sorted(tally.values(), key=lambda x: -x["lines"])[:limit]:
            mv = chess.Move.from_uci(e["uci"])
            if mv in board.legal_moves:
                out.append({"san": board.san(mv), "uci": e["uci"], "named_lines": e["lines"], "leads_to": e["example"], "eco": e["eco"]})
        return out
