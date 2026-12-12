import asyncio
import os

import chess

from chessvision.safety.gate import SafetyGate
from chessvision.safety.guardian import Guardian
from chessvision.safety.window_probe import WindowInfo
from chessvision.watcher.live import infer_move


def win(title, pid=4242, proc="chrome.exe"):
    return WindowInfo(hwnd=1, title=title, pid=pid, process_name=proc, rect=(0, 0, 100, 100))


async def test_guardian_locks_gate_on_live_window():
    gate = SafetyGate()
    windows = [win("Inbox - Mail", proc="outlook.exe"), win("Live Chess - Chess.com")]
    g = Guardian(gate, extra_keywords=lambda: [], lister=lambda: windows)
    live = await g.scan_once()
    assert live == ["Live Chess - Chess.com"] and gate.locked
    assert not gate.check_analysis("manual", "8/8/8/8/8/8/8/K6k").allowed


async def test_guardian_ignores_own_windows_and_analysis_pages():
    gate = SafetyGate()
    windows = [win("ChessVision AI - Live Chess", pid=999), win("Analysis Board - Chess.com"), win("Live Chess - Chess.com", pid=os.getpid())]
    g = Guardian(gate, extra_keywords=lambda: [], lister=lambda: windows)
    assert await g.scan_once() == [] and not gate.locked


async def test_guardian_loop_runs_and_stops():
    gate = SafetyGate()
    g = Guardian(gate, extra_keywords=lambda: [], lister=lambda: [win("Blitz game - lichess.org")], interval_s=0.05)
    g.start()
    await asyncio.sleep(0.15)
    assert gate.locked and g.status()["running"]
    await g.stop()
    assert not g.status()["running"]


def test_infer_move_determines_side_to_move():
    start = chess.Board().fen()
    after_e4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR"
    res = infer_move(start, after_e4)
    assert res is not None
    board, mv, san = res
    assert san == "e4" and board.turn == chess.BLACK
    # Previous position had the wrong side to move recorded: still found.
    wrong = chess.Board().fen().replace(" w ", " b ")
    assert infer_move(wrong, after_e4)[2] == "e4"
    assert infer_move(start, "8/8/8/8/8/8/8/K6k") is None
    assert infer_move(None, after_e4) is None
