#!/usr/bin/env python3
"""Compile the Lichess chess-openings TSV files (CC0) into the backend data file.

Usage:  python scripts/build_openings.py [--src DIR]
Downloads a.tsv..e.tsv from github.com/lichess-org/chess-openings when --src is
not given, then writes backend/chessvision/openings/data/openings.tsv.gz with
columns eco, name, pgn, uci, epd, ply_count.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import sys
import urllib.request
from pathlib import Path

import chess
import chess.pgn

BASE = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"
OUT = Path(__file__).resolve().parents[1] / "backend" / "chessvision" / "openings" / "data" / "openings.tsv.gz"


def load(src: Path | None) -> list[dict]:
    rows = []
    for part in "abcde":
        if src:
            text = (src / f"{part}.tsv").read_text("utf-8")
        else:
            with urllib.request.urlopen(BASE.format(part), timeout=30) as r:
                text = r.read().decode("utf-8")
        rows.extend(csv.DictReader(io.StringIO(text), delimiter="\t"))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path)
    args = ap.parse_args()
    rows = load(args.src)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with gzip.open(OUT, "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["eco", "name", "pgn", "uci", "epd", "ply_count"])
        for row in rows:
            game = chess.pgn.read_game(io.StringIO(row["pgn"]))
            if game is None:
                continue
            board = game.board()
            ucis = []
            for mv in game.mainline_moves():
                ucis.append(mv.uci())
                board.push(mv)
            w.writerow([row["eco"], row["name"], row["pgn"], " ".join(ucis), board.epd(en_passant="legal"), len(ucis)])
            n += 1
    print(f"wrote {n} openings to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
