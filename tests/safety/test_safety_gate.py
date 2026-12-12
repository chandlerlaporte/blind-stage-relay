import pytest

from chessvision.safety.context import ContextVerdict
from chessvision.safety.gate import SafetyGate

PLACEMENT = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR"
OTHER = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def verdict(kind):
    return ContextVerdict(kind, f"{kind}_reason", f"{kind} message", "chess.com", "title")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def gate(clock):
    events = []
    g = SafetyGate(clock=clock, on_event=lambda *a: events.append(a))
    g.events = events
    return g


def test_screen_positions_fail_closed_without_clearance(gate):
    d = gate.check_analysis("screen", PLACEMENT)
    assert not d.allowed and d.reason_code == "screen_context_unverified"


def test_unknown_context_gives_no_clearance(gate):
    d = gate.evaluate_screen(PLACEMENT, verdict("unknown"))
    assert not d.allowed
    assert not gate.check_analysis("screen", PLACEMENT).allowed


def test_analysis_context_grants_clearance_for_that_position_only(gate):
    assert gate.evaluate_screen(PLACEMENT, verdict("analysis")).allowed
    assert gate.check_analysis("screen", PLACEMENT).allowed
    assert not gate.check_analysis("screen", OTHER).allowed


def test_clearance_expires(gate, clock):
    gate.evaluate_screen(PLACEMENT, verdict("offline"))
    clock.t += gate.clearance_ttl + 1
    assert not gate.check_analysis("screen", PLACEMENT).allowed


def test_live_game_locks_every_source(gate, clock):
    gate.evaluate_screen(PLACEMENT, verdict("analysis"))
    d = gate.evaluate_screen(OTHER, verdict("active_game"))
    assert not d.allowed and d.reason_code == "live_game_lockout"
    for src in ("manual", "pgn", "image", "offline", "demo", "screen", "review"):
        dd = gate.check_analysis(src, "8/8/8/8/8/8/8/K6k")
        assert not dd.allowed and dd.reason_code == "live_game_lockout", src
    assert gate.status()["locked"]
    assert any(e[1] == "live_game_detected" for e in gate.events)


def test_lockout_voids_existing_clearances(gate, clock):
    gate.evaluate_screen(PLACEMENT, verdict("analysis"))
    gate.report_live_game(verdict("active_game"), "guardian")
    clock.t += gate.lockout_seconds + 1
    assert not gate.locked
    assert not gate.check_analysis("screen", PLACEMENT).allowed  # must be re-verified


def test_lockout_extends_while_game_visible(gate, clock):
    gate.report_live_game(verdict("active_game"), "guardian")
    for _ in range(5):
        clock.t += gate.lockout_seconds - 10
        gate.report_live_game(verdict("active_game"), "guardian")
        assert gate.locked
    clock.t += gate.lockout_seconds + 1
    assert not gate.locked
    assert gate.check_analysis("manual", PLACEMENT).allowed


def test_blocked_screen_position_cannot_be_reentered_manually(gate, clock):
    gate.evaluate_screen(OTHER, verdict("unknown"))
    for src in ("manual", "image", "pgn"):
        d = gate.check_analysis(src, OTHER)
        assert not d.allowed and d.reason_code == "matches_blocked_screen_position"
    assert gate.check_analysis("manual", PLACEMENT).allowed
    clock.t += gate.blocked_memory_seconds + 1
    assert gate.check_analysis("manual", OTHER).allowed


def test_unknown_source_rejected(gate):
    assert not gate.check_analysis("chesscom_api", PLACEMENT).allowed


def test_manual_allowed_by_default(gate):
    d = gate.check_analysis("manual", PLACEMENT)
    assert d.allowed and d.reason_code == "source_allowed"
