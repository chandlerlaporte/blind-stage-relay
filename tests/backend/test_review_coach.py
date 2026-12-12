"""Coach comments, refined grades, game accuracy and online import of finished games."""

import json
import time

import chess
import httpx
import pytest
from conftest import requires_engine, sample_pgn
from test_api import H, client  # noqa: F401  (fixture)

from chessvision.analysis.classification import classify, game_accuracy
from chessvision.analysis.commentary import material_change, settled_line, trade_phrase

BASE = dict(
    win_loss=0.0, played_is_best=False, second_best_gap=None, sacrifice_points=0, win_after_for_mover=50.0,
    win_before_for_mover=50.0, in_book=False, best_is_forcing_tactic=False, best_vs_played_gap=0.0,
)


# ---------------------------------------------------------------- pure helpers
def test_trade_phrases_count_settled_material_only():
    start = chess.Board("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
    end = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")  # queen for rook
    assert trade_phrase(material_change(start, end, chess.WHITE)) == "wins the queen for a rook"
    knight_for_bishop = material_change(chess.Board("4k3/8/2n5/8/8/8/3B4/4K3 w - - 0 1"), chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1"), chess.WHITE)
    assert trade_phrase(knight_for_bishop) is None  # minor for minor is even
    exch = material_change(chess.Board("4k3/8/2r5/8/8/8/3B4/4K3 w - - 0 1"), chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1"), chess.WHITE)
    assert trade_phrase(exch) == "wins the exchange"


def test_settled_line_never_stops_mid_exchange():
    # 1. Nxe5 Nxe5 2. d4: stopping after 1. Nxe5 would count a pawn that is recaptured.
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
    end, sans, mated = settled_line(b, ["f3e5", "c6e5", "d2d4"], max_plies=1)
    assert sans == [] and not mated  # the only legal cut is before the exchange
    end, sans, _ = settled_line(b, ["f3e5", "c6e5", "d2d4"], max_plies=3)
    assert sans == ["Nxe5", "Nxe5", "d4"]
    _, sans, mated = settled_line(chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"), ["a1a8"], 6)
    assert mated and sans == ["Ra8#"]


def test_allowing_mate_is_a_blunder_and_forced_replies_are_not_great():
    assert classify(**{**BASE, "win_loss": 4.0, "allows_mate": True})[0] == "blunder"
    great = {**BASE, "played_is_best": True, "second_best_gap": 30.0}
    assert classify(**great)[0] == "strong"
    assert classify(**{**great, "trivial": True})[0] == "best"
    assert classify(**{**BASE, "win_loss": 1.0})[0] == "excellent"
    assert classify(**{**BASE, "win_loss": 5.0})[0] == "good"


def test_game_accuracy_punishes_large_errors():
    steady = [50.0 + (i % 2) for i in range(41)]
    acc = game_accuracy(steady)
    assert acc["white"] > 95 and acc["black"] > 95
    blunder = steady[:21] + [5.0] * 20  # White throws the game away with move 11
    acc2 = game_accuracy(blunder)
    assert acc2["white"] < acc["white"] - 10
    assert game_accuracy([50.0]) == {"white": None, "black": None}


# ---------------------------------------------------------------- full review
def _review(c, pgn: str) -> dict:
    gid = c.post("/api/games/import", json={"pgn": pgn}, headers=H).json()["games"][0]["id"]
    job = c.post(f"/api/games/{gid}/review", json={}, headers=H).json()
    for _ in range(300):
        j = c.get(f"/api/reviews/jobs/{job['id']}", headers=H).json()
        if j["status"] not in ("queued", "running"):
            break
        time.sleep(0.1)
    assert j["status"] == "complete", j
    return {"gid": gid, **c.get(f"/api/games/{gid}/review", headers=H).json()["review"]}


@requires_engine
def test_every_move_gets_a_grounded_comment(client):  # noqa: F811
    rev = _review(client, sample_pgn("practice_trap"))
    assert rev["version"] == 2
    moves = rev["moves"]
    assert all(m["comment"]["headline"].startswith(m["san"]) for m in moves)
    # Opening moves name the opening line from the database.
    assert "Italian Game" in " ".join(moves[4]["comment"]["details"])
    # 7. Be2 allows Nf3#: a blunder whose comment shows the mating line.
    be2 = moves[12]
    assert be2["san"] == "Be2" and be2["category"] == "blunder"
    assert any("forced mate in 1" in d and "Nf3#" in d for d in be2["comment"]["details"])
    assert moves[-1]["comment"]["headline"] == "Nf3# is checkmate."
    # Every 'better was' move named in a comment is the engine's best move.
    for m in moves:
        for d in m["comment"]["details"]:
            if d.startswith("Better was") or d.startswith("This misses"):
                assert m["best_san"] in d
    # The game summary is written from those comments, without Claude.
    ex = client.post(f"/api/games/{rev['gid']}/review/explain", json={"force_offline": True}, headers=H).json()["explanation"]
    assert "Black won" in ex["overview"] and "Be2" in ex["overview"] + json.dumps(ex["key_mistakes"])
    assert rev["summary"]["white"]["accuracy"] < rev["summary"]["black"]["accuracy"]


@requires_engine
def test_old_reviews_are_rebuilt_with_comments(client):  # noqa: F811
    rev = _review(client, sample_pgn("practice_trap"))
    st = client.st
    stored = st.repos.reviews.get(rev["gid"])
    old = dict(stored["review"])
    old.pop("version")
    for m in old["moves"]:
        m.pop("comment", None)
    st.repos.reviews.put(game_id=rev["gid"], config_hash=st.analysis.config_hash(st.review.review_config()), review=old, classifications=[])
    job = client.post(f"/api/games/{rev['gid']}/review", json={}, headers=H).json()
    for _ in range(200):
        j = client.get(f"/api/reviews/jobs/{job['id']}", headers=H).json()
        if j["status"] not in ("queued", "running"):
            break
        time.sleep(0.1)
    assert j["message"] == "Review complete."
    again = client.get(f"/api/games/{rev['gid']}/review", headers=H).json()["review"]
    assert again["version"] == 2 and "comment" in again["moves"][0]


# ---------------------------------------------------------------- online import
CC_GAME = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.01"]
[White "{w}"]
[Black "{b}"]
[Result "{r}"]
[EndTime "12:00:00 GMT+0000"]
[Link "https://www.chess.com/game/live/{n}"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3# {r}
"""


def _cc(n, r="0-1", rules="chess", end=0):
    pgn = CC_GAME.format(w="me_player", b=f"opp{n}", r=r, n=n)
    if n == 2:  # vary the moves so the game hash differs
        pgn = pgn.replace("7. Be2 Nf3#", "7. Qe2 Qxe2#").replace("Qxe4+ 7. Qe2 Qxe2#", "Qxe4+ 7. Be2 Nf3#")
    return {"url": f"https://www.chess.com/game/live/{n}", "pgn": pgn.replace('[White "me_player"]', f'[White "me_player{n}"]'), "rules": rules, "end_time": end, "time_class": "blitz"}


def _transport(seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        url = str(request.url)
        if url == "https://api.chess.com/pub/player/me_player/games/archives":
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/me_player/games/2026/11", "https://api.chess.com/pub/player/me_player/games/2026/12"]})
        if url == "https://api.chess.com/pub/player/me_player/games/2026/12":
            return httpx.Response(200, json={"games": [_cc(1, end=100), _cc(2, end=300), _cc(3, rules="chess960", end=400), _cc(4, r="*", end=500)]})
        if url == "https://api.chess.com/pub/player/me_player/games/2026/11":
            return httpx.Response(200, json={"games": [_cc(5, end=50)]})
        if "api.chess.com/pub/player/nobody" in url:
            return httpx.Response(404, json={"message": "not found"})
        if "api.chess.com/pub/player/busy" in url:
            return httpx.Response(429)
        if url.startswith("https://lichess.org/api/games/user/me_player"):
            assert request.url.params["ongoing"] == "false"
            body = (CC_GAME.format(w="me_player", b="x", r="1-0", n=7).replace("Chess.com", "https://lichess.org/abc") + "\n\n"
                    + CC_GAME.format(w="me_player", b="y", r="*", n=8).replace("Chess.com", "https://lichess.org/def"))
            return httpx.Response(200, text=body)
        if "lichess.org/api/games/user/offline" in url:
            raise httpx.ConnectError("no route")
        return httpx.Response(500)
    return httpx.MockTransport(handler)


def test_online_import_takes_finished_standard_games_only(client):  # noqa: F811
    seen: list = []
    client.st.online_transport = _transport(seen)
    r = client.post("/api/games/import/online", json={"site": "chesscom", "username": "me_player", "max_games": 10}, headers=H)
    assert r.status_code == 200, r.text
    body = r.json()
    # Game 3 is Chess960 and game 4 has no result: both are skipped.
    assert body["fetched"] == 3 and body["imported"] == 3
    assert [g["white"] for g in body["games"]] == ["me_player2", "me_player1", "me_player5"]  # newest first
    assert body["newest_id"] == body["games"][0]["id"]
    assert all(g["result"] in ("1-0", "0-1", "1/2-1/2") for g in body["games"])
    # Requests carry a plain User-Agent and no credentials of any kind.
    for req in seen:
        assert "ChessVision-AI" in req.headers["user-agent"]
        assert "authorization" not in req.headers and "cookie" not in req.headers
    again = client.post("/api/games/import/online", json={"site": "chesscom", "username": "me_player"}, headers=H).json()
    assert again["imported"] == 0 and again["duplicates"] == 3
    lic = client.post("/api/games/import/online", json={"site": "lichess", "username": "me_player"}, headers=H).json()
    assert lic["fetched"] == 1 and lic["games"][0]["result"] == "1-0"


@pytest.mark.parametrize(
    "site,user,status,code",
    [("chesscom", "nobody", 404, "user_not_found"), ("chesscom", "busy", 429, "rate_limited"), ("lichess", "offline", 502, "network")],
)
def test_online_import_errors(client, site, user, status, code):  # noqa: F811
    client.st.online_transport = _transport([])
    r = client.post("/api/games/import/online", json={"site": site, "username": user}, headers=H)
    assert r.status_code == status and r.json()["detail"]["error"] == code


def test_online_import_validates_input(client):  # noqa: F811
    client.st.online_transport = _transport([])
    for bad in ({"site": "chesscom", "username": "a/b"}, {"site": "other", "username": "me_player"}, {"site": "chesscom", "username": "me_player", "max_games": 500}):
        assert client.post("/api/games/import/online", json=bad, headers=H).status_code == 422
    assert client.patch("/api/settings", json={"chesscom_username": "bad name!"}, headers=H).status_code == 422
    ok = client.patch("/api/settings", json={"chesscom_username": "me_player", "auto_import_minutes": 5}, headers=H)
    assert ok.status_code == 200
