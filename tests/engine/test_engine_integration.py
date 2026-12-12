import asyncio

import chess
import pytest
from conftest import RESOURCES, requires_engine

from chessvision.analysis.service import AnalysisService
from chessvision.engine import EngineManager, EngineUnavailable
from chessvision.openings import OpeningBook
from chessvision.safety.gate import SafetyGate
from chessvision.settings_service import SettingsService

pytestmark = [requires_engine, pytest.mark.engine]


@pytest.fixture
async def engine():
    e = EngineManager(RESOURCES, threads=1, hash_mb=32)
    await e.start()
    yield e
    await e.stop()


@pytest.fixture
async def service(engine, repos):
    settings = SettingsService(repos)
    book = OpeningBook(repos)
    book.ensure_loaded()
    return AnalysisService(engine, repos, settings, SafetyGate(), book)


async def test_engine_starts_and_identifies(engine):
    assert engine.status.running and "Stockfish" in engine.status.name


async def test_multipv_three_distinct_legal_candidates(service):
    board = chess.Board()
    res = await service.analyze(board.fen(), source="manual", depth=10, time_ms=2000, multipv=3)
    cands = res["engine"]["candidates"]
    assert len(cands) == 3
    assert len({c["uci"] for c in cands}) == 3
    for c in cands:
        mv = chess.Move.from_uci(c["uci"])
        assert mv in board.legal_moves
        assert board.san(mv) == c["san"]
        # PV must be a legal sequence and SAN must match
        b = board.copy()
        for u, s in zip(c["pv_uci"], c["pv_san"]):
            m = chess.Move.from_uci(u)
            assert m in b.legal_moves and b.san(m) == s
            b.push(m)
        assert c["depth"] >= 1 and "eval_text" in c
    assert res["engine"]["candidates"][0]["rank"] == 1


async def test_mate_detection(service):
    res = await service.analyze("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", source="manual", depth=8, time_ms=1000)
    best = res["engine"]["candidates"][0]
    assert best["san"] == "Ra8#"
    assert best["mate"] == 1 and best["eval_text"] == "#1"


async def test_black_to_move_perspective(service):
    # Black mates in one: evaluation from White's point of view is negative mate.
    res = await service.analyze("r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", source="manual", depth=8, time_ms=1000)
    assert res["engine"]["candidates"][0]["san"] == "Ra1#"
    assert res["engine"]["evaluation"]["text"].startswith("-#")


async def test_terminal_positions(service):
    mate = await service.analyze("R5k1/5ppp/8/8/8/8/5PPP/6K1 b - - 1 1", source="manual", depth=5)
    assert mate["engine"]["candidates"] == [] and mate["game_state"]["is_checkmate"]
    stale = await service.analyze("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", source="manual", depth=5)
    assert stale["game_state"]["is_stalemate"] and stale["engine"]["candidates"] == []


async def test_cache_memory_and_database(service, repos, engine):
    fen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    a = await service.analyze(fen, source="manual", depth=8, time_ms=500, include_threats=False)
    runs = service.stats["engine_runs"]
    b = await service.analyze(fen, source="manual", depth=8, time_ms=500, include_threats=False)
    assert service.stats["engine_runs"] == runs and b["cached"]
    assert a["engine"]["candidates"][0]["uci"] == b["engine"]["candidates"][0]["uci"]
    # A new service over the same DB uses the stored evaluation.
    svc2 = AnalysisService(engine, repos, service.settings, SafetyGate(), service.book)
    c = await svc2.analyze(fen, source="manual", depth=8, time_ms=500, include_threats=False)
    assert c["cached"] and svc2.stats["cache_hits_db"] == 1 and svc2.stats["engine_runs"] == 0


async def test_concurrent_requests_coalesce(service):
    fen = "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    r = await asyncio.gather(*[service.analyze(fen, source="manual", depth=8, time_ms=500, include_threats=False) for _ in range(4)])
    assert service.stats["engine_runs"] == 1
    assert len({x["engine"]["candidates"][0]["uci"] for x in r}) == 1


async def test_threat_detection(service):
    # Black threatens Qxh2# (queen h4 + bishop d6 battery against h2).
    fen = "r1b1k2r/pppp1ppp/2nb4/8/7q/2N2N2/PPPP1PPP/R1BQKB1R w KQkq - 0 1"
    res = await service.analyze(fen, source="manual", depth=8, time_ms=800, include_threats=True)
    threat = res["tactics"]["threat"]
    assert threat is not None and threat["by"] == "black" and threat["move_san"]


async def test_progress_callback(service):
    seen = []

    async def cb(p):
        seen.append(p)

    await service.analyze("r1bq1rk1/pp2bppp/2n1pn2/3p4/2PP4/2N1PN2/PP3PPP/R2QKB1R w KQ - 0 8", source="manual", depth=16, time_ms=3000, on_progress=cb)
    assert seen and "depth" in seen[-1]


async def test_engine_recovers_after_crash(service, engine):
    engine._transport.kill()
    await asyncio.sleep(0.3)
    res = await service.analyze("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", source="manual", depth=6, time_ms=300)
    assert res["engine"]["candidates"]
    assert engine.status.running


async def test_missing_binary_reports_error(tmp_path):
    e = EngineManager(tmp_path, configured_path=str(tmp_path / "nope.exe"))
    e.resources_dir = tmp_path
    import chessvision.engine.manager as m

    orig = m.shutil.which
    m.shutil.which = lambda *_a, **_k: None
    try:
        cands = m.candidate_binaries(tmp_path, str(tmp_path / "nope.exe"))
        if cands:  # /usr/games/stockfish present on this machine
            pytest.skip("system stockfish installed")
        with pytest.raises(EngineUnavailable):
            await e.start()
        assert e.status.error
    finally:
        m.shutil.which = orig
