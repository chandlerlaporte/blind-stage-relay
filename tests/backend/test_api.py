"""HTTP API tests through FastAPI's TestClient (lifespan runs: engine starts)."""

import base64
import time

import chess
import pytest
from conftest import requires_engine, sample_pgn
from fastapi.testclient import TestClient

from chessvision.api.app import create_app
from chessvision.api.state import AppState
from chessvision.safety.context import WindowContext
from chessvision.safety.window_probe import WindowInfo
from chessvision.vision.service import encode_png
from chessvision.vision.synthetic import embed_in_screenshot, render_board

pytestmark = requires_engine
H = {"X-ChessVision-Token": "test-token"}
ITALIAN = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


class Env:
    title = "Analysis Board - Chess.com - Google Chrome"
    windows: list = []
    frame = embed_in_screenshot(render_board(ITALIAN, 400), canvas=(800, 600), offset=(100, 80))


@pytest.fixture
def client(config):
    env = Env()
    env.windows = []
    st = AppState.build(
        config,
        grabber=lambda region: env.frame,
        context_probe=lambda region: WindowContext(env.title, "chrome.exe"),
        guardian_lister=lambda: env.windows,
    )
    app = create_app(st, allowed_hosts=["testserver", "127.0.0.1"])
    with TestClient(app) as c:
        c.env, c.st = env, st
        st.settings.update({"preset": "quick", "review_depth": 8, "review_time_ms": 150})
        yield c


def test_health_is_public_but_api_needs_token(client):
    assert client.get("/api/health").json()["ok"]
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"X-ChessVision-Token": "wrong"}).status_code == 401
    st = client.get("/api/status", headers=H).json()
    assert st["engine"]["running"] and st["ai"]["reason"] == "no_api_key"


def test_untrusted_host_rejected(client):
    r = client.get("/api/health", headers={"Host": "evil.example"})
    assert r.status_code == 400


def test_internal_endpoints_need_admin_token(client):
    assert client.post("/api/internal/credentials", json={"anthropic_api_key": "sk-ant-x"}, headers=H).status_code == 401
    r = client.post("/api/internal/credentials", json={"anthropic_api_key": "sk-ant-x"}, headers={"X-ChessVision-Admin": "admin-token"})
    assert r.json() == {"anthropic_api_key_set": True}
    assert client.get("/api/ai", headers=H).json()["available"]
    # The key is never returned by any endpoint.
    assert "sk-ant-x" not in client.get("/api/status", headers=H).text
    assert "sk-ant-x" not in client.get("/api/settings", headers=H).text
    client.post("/api/internal/credentials", json={"anthropic_api_key": None}, headers={"X-ChessVision-Admin": "admin-token"})
    assert not client.get("/api/ai", headers=H).json()["available"]


def test_settings_roundtrip_and_validation(client):
    r = client.patch("/api/settings", json={"multipv": 2, "capture_interval_ms": 800}, headers=H)
    assert r.status_code == 200 and r.json()["multipv"] == 2
    assert client.patch("/api/settings", json={"multipv": 0}, headers=H).status_code == 422
    assert client.patch("/api/settings", json={"bogus": 1}, headers=H).status_code == 422


def test_position_validate_and_move(client):
    r = client.post("/api/position/validate", json={"fen": ITALIAN}, headers=H).json()
    assert r["valid"] and any(m["san"] == "Bc4" for m in r["legal_moves"]) and r["opening"]
    bad = client.post("/api/position/validate", json={"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}, headers=H).json()
    assert not bad["valid"]
    mv = client.post("/api/position/move", json={"fen": ITALIAN, "move": "Bb5"}, headers=H).json()
    assert mv["uci"] == "f1b5" and " b " in mv["fen"]
    assert client.post("/api/position/move", json={"fen": ITALIAN, "move": "Ke3"}, headers=H).status_code == 422


def test_manual_analysis_and_explain_offline(client):
    r = client.post("/api/analysis", json={"fen": ITALIAN, "multipv": 3}, headers=H)
    assert r.status_code == 200
    d = r.json()
    assert len(d["engine"]["candidates"]) == 3 and d["safety"]["allowed"]
    e = client.post("/api/analysis/explain", json={"fen": ITALIAN}, headers=H).json()
    assert e["explanation"]["generator"] == "offline" and e["analysis"]["cached"]


def test_invalid_requests(client):
    assert client.post("/api/analysis", json={"fen": "x"}, headers=H).status_code == 422
    assert client.post("/api/analysis", json={"fen": ITALIAN, "source": "review"}, headers=H).status_code == 422
    assert client.post("/api/analysis", json={"fen": ITALIAN, "depth": 999}, headers=H).status_code == 422
    r = client.post("/api/analysis", json={"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}, headers=H)
    assert r.status_code == 422 and r.json()["detail"]["error"] == "invalid_position"


def test_screen_analysis_requires_capture_clearance(client):
    r = client.post("/api/analysis", json={"fen": ITALIAN, "source": "screen"}, headers=H)
    assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "screen_context_unverified"
    cap = client.post("/api/vision/capture", json={"region": {"left": 0, "top": 0, "width": 800, "height": 600}}, headers=H).json()
    assert cap["recognition"]["board_fen"] == chess.Board(ITALIAN).board_fen()
    assert cap["decision"]["allowed"] and cap["context"]["kind"] == "analysis"
    r = client.post("/api/analysis", json={"fen": cap["recognition"]["fen"], "source": "screen"}, headers=H)
    assert r.status_code == 200


def test_capture_on_live_game_locks_everything(client):
    client.env.title = "Live Chess - Chess.com - Google Chrome"
    cap = client.post("/api/vision/capture", json={"region": {"left": 0, "top": 0, "width": 800, "height": 600}}, headers=H).json()
    assert cap["recognition"]["status"] == "ok"  # recognition still works
    assert not cap["decision"]["allowed"] and cap["decision"]["reason_code"] == "live_game_lockout"
    for src in ("screen", "manual", "image"):
        r = client.post("/api/analysis", json={"fen": ITALIAN, "source": src}, headers=H)
        assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "live_game_lockout"
    assert client.get("/api/safety", headers=H).json()["locked"]
    ev = client.get("/api/safety/events", headers=H).json()["events"]
    assert any(e["reason_code"] == "live_game_detected" for e in ev)


def test_guardian_lockout_blocks_manual_analysis(client):
    client.env.windows.append(WindowInfo(1, "Blitz game • lichess.org", 4242, "firefox.exe", (0, 0, 10, 10)))
    import asyncio

    asyncio.run(client.st.guardian.scan_once())
    r = client.post("/api/analysis", json={"fen": ITALIAN}, headers=H)
    assert r.status_code == 403


def test_image_upload_recognition(client):
    img = "data:image/png;base64," + base64.b64encode(encode_png(render_board(ITALIAN, 400, "brown"))).decode()
    r = client.post("/api/vision/recognize-image", json={"image": img}, headers=H).json()
    assert r["recognition"]["board_fen"] == chess.Board(ITALIAN).board_fen() and r["source"] == "image"
    bad = client.post("/api/vision/recognize-image", json={"image": "data:image/png;base64," + "A" * 40}, headers=H)
    assert bad.status_code == 422


def test_calibration_profiles(client):
    img = "data:image/png;base64," + base64.b64encode(encode_png(render_board(chess.STARTING_FEN, 400))).decode()
    r = client.post("/api/vision/calibrate", json={"name": "My theme", "image": img}, headers=H)
    assert r.status_code == 200 and r.json()["self_check"]
    profs = client.get("/api/vision/profiles", headers=H).json()
    assert profs["active_profile_id"] == r.json()["profile_id"] and len(profs["profiles"]) == 1
    assert client.post("/api/vision/profiles/deactivate", headers=H).json()["active_profile_id"] is None
    assert client.delete(f"/api/vision/profiles/{r.json()['profile_id']}", headers=H).status_code == 200


def test_pgn_import_dedupe_review_and_stats(client):
    r = client.post("/api/games/import", json={"pgn": sample_pgn("practice_trap")}, headers=H).json()
    assert r["imported"] == 1
    gid = r["games"][0]["id"]
    assert client.post("/api/games/import", json={"pgn": sample_pgn("practice_trap")}, headers=H).json()["duplicates"] == 1
    game = client.get(f"/api/games/{gid}", headers=H).json()
    assert len(game["moves"]) == 14 and game["game"]["opening_name"]
    job = client.post(f"/api/games/{gid}/review", json={}, headers=H).json()
    for _ in range(200):
        j = client.get(f"/api/reviews/jobs/{job['id']}", headers=H).json()
        if j["status"] not in ("queued", "running"):
            break
        time.sleep(0.1)
    assert j["status"] == "complete", j
    rev = client.get(f"/api/games/{gid}/review", headers=H).json()["review"]
    assert len(rev["moves"]) == 14 and rev["graph"][0]["ply"] == 0
    cats = {m["category"] for m in rev["moves"]}
    assert cats <= {"brilliant", "strong", "best", "excellent", "good", "book", "inaccuracy", "mistake", "blunder"}
    assert rev["summary"]["white"]["accuracy"] < rev["summary"]["black"]["accuracy"]
    summary = client.post(f"/api/games/{gid}/review/explain", json={}, headers=H).json()
    assert summary["generator"] == "offline"
    stats = client.get("/api/stats", headers=H).json()
    assert stats["games_analyzed"] == 1 and stats["games_imported"] == 1
    # Second review request loads the stored review instead of re-running the engine.
    job2 = client.post(f"/api/games/{gid}/review", json={}, headers=H).json()
    time.sleep(0.2)
    assert client.get(f"/api/reviews/jobs/{job2['id']}", headers=H).json()["message"] == "Loaded saved review."


def test_unfinished_online_game_cannot_be_reviewed(client):
    gid = client.post("/api/games/import", json={"pgn": sample_pgn("unfinished_online")}, headers=H).json()["games"][0]["id"]
    r = client.post(f"/api/games/{gid}/review", json={}, headers=H)
    assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "unfinished_online_game"


def test_invalid_pgn_rejected(client):
    r = client.post("/api/games/import", json={"pgn": "hello"}, headers=H)
    assert r.status_code == 422 and r.json()["detail"]["error"] == "invalid_pgn"
    assert client.get("/api/games/9999", headers=H).status_code == 404


def test_websocket_requires_token_and_streams_events(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/ws?token=bad") as ws:
            ws.receive_json()
    with client.websocket_connect("/api/ws?token=test-token") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        client.post("/api/analysis", json={"fen": "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", "request_id": "r1", "depth": 12, "time_ms": 1500}, headers=H)
        msg = ws.receive_json()
        assert msg["type"] == "analysis.progress" and msg["data"]["request_id"] == "r1"


def test_sample_board_endpoint(client):
    r = client.get("/api/vision/sample-board?theme=blue", headers=H).json()
    assert r["image"].startswith("data:image/png;base64,")


def test_sample_pgns_are_offline_finished_games(client):
    samples = client.get("/api/samples/pgn", headers=H).json()["samples"]
    assert {s["name"] for s in samples} >= {"Opera Game", "Practice Trap"}
    r = client.post("/api/games/import", headers=H, json={"pgn": "\n\n".join(s["pgn"] for s in samples), "source": "sample"}).json()
    assert r["imported"] + r["duplicates"] == len(samples)
    assert all(g["result"] in {"1-0", "0-1", "1/2-1/2"} for g in r["games"])
