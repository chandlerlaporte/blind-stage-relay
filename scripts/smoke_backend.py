#!/usr/bin/env python3
"""Start a backend exactly as the desktop app does and check it end to end.

  python scripts/smoke_backend.py                                   # dev interpreter (this one)
  python scripts/smoke_backend.py --python resources/python-win/python.exe --isolated   # bundled runtime

Checks: READY handshake, token auth, Stockfish analysis, the fair-play gate on an
unverified screen source, sample PGN import, and clean exit when stdin closes.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def call(base: str, token: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(f"{base}/api{path}", method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("X-ChessVision-Token", token)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - localhost only
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--isolated", action="store_true", help="run with -I like the packaged app")
    args = ap.parse_args()
    token = secrets.token_urlsafe(24)
    data = tempfile.mkdtemp(prefix="cv-smoke-")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ANTHROPIC"))}
    env.update(
        CHESSVISION_API_TOKEN=token,
        CHESSVISION_ADMIN_TOKEN=secrets.token_urlsafe(24),
        CHESSVISION_DATA_DIR=data,
        CHESSVISION_RESOURCES_DIR=str(ROOT / "resources"),
        CHESSVISION_PORT="0",
        CHESSVISION_WATCH_STDIN="1",
    )
    cmd = [args.python, *(["-I"] if args.isolated else []), "-m", "chessvision.server"]
    cwd = None if args.isolated else str(ROOT / "backend")
    if not args.isolated:
        env["PYTHONPATH"] = str(ROOT / "backend")
    t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    port = None
    assert proc.stdout is not None
    for line in proc.stdout:
        print("  |", line.rstrip())
        if line.startswith("CHESSVISION_READY "):
            port = json.loads(line.split(" ", 1)[1])["port"]
            break
        if time.time() - t0 > 90:
            break
    if not port:
        print("FAIL: backend did not report READY")
        proc.kill()
        return 1
    base = f"http://127.0.0.1:{port}"
    print(f"READY after {time.time() - t0:.1f}s on {base}")
    failures = []

    def check(name: str, ok: bool, detail: object = "") -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {name} {detail if not ok else ''}")
        if not ok:
            failures.append(name)

    status, _ = call(base, "wrong", "GET", "/status")
    check("rejects a wrong token", status == 401)
    status, st = call(base, token, "GET", "/status")
    check("engine running", status == 200 and st["engine"]["running"], st.get("engine"))
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    status, a = call(base, token, "POST", "/analysis", {"fen": fen, "source": "manual", "preset": "quick"})
    check("finds mate in one (Qxf7#)", status == 200 and a["engine"]["best_move"]["san"] == "Qxf7#", a.get("engine", a))
    status, a = call(base, token, "POST", "/analysis", {"fen": fen, "source": "screen"})
    check("unverified screen source is refused", status == 403 and a["detail"]["error"] == "blocked", a)
    status, s = call(base, token, "GET", "/samples/pgn")
    pgn = "\n\n".join(x["pgn"] for x in s.get("samples", []))
    status, imp = call(base, token, "POST", "/games/import", {"pgn": pgn, "source": "sample"})
    check("imports sample games", status == 200 and imp["imported"] >= 3, imp)
    status, op = call(base, token, "POST", "/openings/identify", {"fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "history_uci": ["e2e4"]})
    check("opening database loaded", status == 200 and op["opening"] and op["opening"]["eco"].startswith("B00"), op)

    proc.stdin.close()  # the desktop app closing
    try:
        proc.wait(timeout=20)
        check("exits when the app closes", True)
    except subprocess.TimeoutExpired:
        proc.kill()
        check("exits when the app closes", False)
    print("SMOKE OK" if not failures else f"SMOKE FAILED: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
