"""Claude analyst: structured output validation, correction retry, caching and failure recovery.

The Anthropic client is replaced by a fake; no network calls are made.
"""

import json
from types import SimpleNamespace

import anthropic
import chess
import httpx
import pytest
from conftest import RESOURCES, requires_engine

from chessvision.ai.analyst import FALLBACK_BETA, ClaudeAnalyst
from chessvision.ai.validation import validate_position_explanation, validate_review_explanation
from chessvision.analysis.service import AnalysisService
from chessvision.engine import EngineManager
from chessvision.openings import OpeningBook
from chessvision.safety.gate import SafetyGate
from chessvision.settings_service import SettingsService

pytestmark = requires_engine
FEN = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeClient:
    def __init__(self, responses):
        self.beta = SimpleNamespace(messages=FakeMessages(responses))
        self.messages = self.beta.messages


def reply(data, stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop,
        content=[SimpleNamespace(type="text", text=json.dumps(data) if not isinstance(data, str) else data)],
        usage=SimpleNamespace(input_tokens=100, output_tokens=50, cache_read_input_tokens=0),
        model="claude-opus-5-5",
    )


def _req():
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def api_error(cls, status):
    return cls("err", response=httpx.Response(status, request=_req()), body=None)


@pytest.fixture
async def analysis(repos):
    engine = EngineManager(RESOURCES, threads=1, hash_mb=32)
    await engine.start()
    settings = SettingsService(repos)
    book = OpeningBook(repos)
    book.ensure_loaded()
    svc = AnalysisService(engine, repos, settings, SafetyGate(), book)
    res = await svc.analyze(FEN, source="manual", depth=10, time_ms=1000, history_uci=["e2e4", "e7e5", "g1f3", "b8c6"])
    yield res
    await engine.stop()


def good_explanation(a):
    c = a["engine"]["candidates"]
    return {
        "summary": "White is slightly better in an open game.",
        "best_move": {"san": c[0]["san"], "why_best": "Develops with tempo."},
        "strategic_purpose": "Development and central control.",
        "tactical_ideas": [{"motif": "pressure on e5", "description": "The e5 pawn is a target."}],
        "opponent_response": {"san": c[0]["pv_san"][1], "explanation": "Natural development."},
        "alternatives": [{"san": x["san"], "assessment": x["eval_text"], "compared_to_best": "Slightly weaker."} for x in c[1:3]],
        "candidate_details": [{"san": x["san"], "strategic_purpose": "dev", "tactical_consequences": "none", "advantages": ["a"], "disadvantages": ["b"]} for x in c[:3]],
        "long_term_plan": "Castle and build in the centre.",
        "weaknesses": [{"side": "black", "description": "e5 needs protection."}],
        "confidence": "medium",
        "uncertainty_notes": [],
    }


def make_analyst(repos, responses, key="sk-ant-test"):
    client = FakeClient(responses)
    settings = SettingsService(repos)
    a = ClaudeAnalyst(repos, settings, key_provider=lambda: key, client_factory=lambda k: client)
    return a, client


async def test_valid_answer_is_accepted_and_request_is_well_formed(repos, analysis):
    analyst, client = make_analyst(repos, [reply(good_explanation(analysis))])
    out = await analyst.explain_position(analysis, ["e4", "e5", "Nf3", "Nc6"])
    assert out["status"] == "ok" and out["generator"] == "claude" and out["validation"]["valid"]
    call = client.beta.messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert "thinking" not in call and "temperature" not in call
    # The engine facts are in the prompt; the API key is not.
    prompt = json.dumps(call["messages"])
    assert analysis["engine"]["candidates"][0]["san"] in prompt and "sk-ant" not in prompt


async def test_wrong_best_move_triggers_one_correction(repos, analysis):
    bad = good_explanation(analysis)
    legal_other = [m for m in chess.Board(FEN).legal_moves if chess.Board(FEN).san(m) not in [c["san"] for c in analysis["engine"]["candidates"]]][0]
    bad["best_move"]["san"] = chess.Board(FEN).san(legal_other)
    analyst, client = make_analyst(repos, [reply(bad), reply(good_explanation(analysis))])
    out = await analyst.explain_position(analysis)
    assert out["status"] == "ok" and len(client.beta.messages.calls) == 2
    second = client.beta.messages.calls[1]["messages"]
    assert second[-1]["role"] == "user" and "best_move" in json.dumps(second[-1])


async def test_still_invalid_after_retry_is_marked_unverified(repos, analysis):
    bad = good_explanation(analysis)
    bad["alternatives"] = [{"san": "Kh1", "assessment": "?", "compared_to_best": "?"}]
    analyst, _ = make_analyst(repos, [reply(bad), reply(bad)])
    out = await analyst.explain_position(analysis)
    assert out["status"] == "unverified" and not out["validation"]["valid"]


async def test_cache_prevents_repeat_calls(repos, analysis):
    analyst, client = make_analyst(repos, [reply(good_explanation(analysis))])
    await analyst.explain_position(analysis)
    out = await analyst.explain_position(analysis)
    assert out["cached"] and len(client.beta.messages.calls) == 1


@pytest.mark.parametrize(
    "error,code",
    [
        (lambda: api_error(anthropic.AuthenticationError, 401), "invalid_api_key"),
        (lambda: api_error(anthropic.RateLimitError, 429), "rate_limited"),
        (lambda: api_error(anthropic.InternalServerError, 500), "api_error"),
        (lambda: anthropic.APIConnectionError(request=_req()), "connection_error"),
    ],
)
async def test_api_failures_fall_back_to_offline(repos, analysis, error, code):
    analyst, _ = make_analyst(repos, [error()])
    out = await analyst.explain_position(analysis)
    assert out["status"] == "fallback" and out["generator"] == "offline" and out["fallback_reason"] == code
    assert out["explanation"]["best_move"]["san"] == analysis["engine"]["candidates"][0]["san"]
    assert analyst.last_error["code"] == code


async def test_refusal_and_truncation_and_bad_json(repos, analysis):
    for resp, code in ((reply({}, stop="refusal"), "refusal"), (reply({}, stop="max_tokens"), "truncated"), (reply("{not json"), "invalid_json")):
        analyst, _ = make_analyst(repos, [resp])
        out = await analyst.explain_position(analysis)
        assert out["status"] == "fallback" and out["fallback_reason"] == code


async def test_no_key_means_demo_mode(repos, analysis):
    analyst, client = make_analyst(repos, [], key=None)
    assert analyst.availability()["reason"] == "no_api_key"
    out = await analyst.explain_position(analysis)
    assert out["generator"] == "offline" and not client.beta.messages.calls


async def test_disabled_in_settings(repos, analysis):
    analyst, client = make_analyst(repos, [])
    analyst.settings.update({"claude_enabled": False})
    out = await analyst.explain_position(analysis)
    assert out["generator"] == "offline" and out["fallback_reason"] == "disabled"


def test_validation_flags_unverified_moves(analysis):
    data = good_explanation(analysis)
    data["tactical_ideas"].append({"motif": "fantasy", "description": "After Qxf7# the game is over."})
    v = validate_position_explanation(data, analysis)
    assert v["valid"] and "Qxf7" in v["unverified_moves"]


def test_validation_rejects_schema_violations(analysis):
    v = validate_position_explanation({"summary": "x"}, analysis)
    assert not v["valid"] and v["errors"][0].startswith("schema")


def test_review_validation_checks_plies():
    review = {"moves": [{"ply": 1, "san": "e4", "category": "book", "best_san": "e4"}, {"ply": 2, "san": "f6", "category": "mistake", "best_san": "e5"}]}
    data = {
        "overview": "o", "strongest_moments": [{"ply": 1, "san": "e4", "explanation": "x"}],
        "key_mistakes": [{"ply": 2, "san": "f6", "better": "e5", "explanation": "weakens"}],
        "missed_opportunities": [], "opening_observations": "", "middlegame_observations": "", "endgame_observations": "",
        "learning_topics": ["king safety"], "uncertainty_notes": [],
    }
    assert validate_review_explanation(data, review)["valid"]
    data["key_mistakes"][0]["better"] = "d5"
    assert not validate_review_explanation(data, review)["valid"]
    data["key_mistakes"][0] = {"ply": 9, "san": "Qh5", "better": None, "explanation": "?"}
    assert not validate_review_explanation(data, review)["valid"]


def test_offline_alternative_wording_with_mates():
    from chessvision.ai.offline_explainer import _compare

    best = {"san": "Qxf7#", "mate": 1, "score_cp": None}
    assert _compare(best, {"san": "Qd1", "mate": None, "score_cp": -155}, None) == "Misses the forced mate in 1 that Qxf7# gives."
    assert _compare({"san": "Qh5", "mate": 3, "score_cp": None}, {"san": "Qg4", "mate": 5, "score_cp": None}, None) == "Also mates, but in 5 instead of 3."
    assert "allows mate" in _compare(best, {"san": "Kf1", "mate": -2, "score_cp": None}, None)
    assert _compare({"san": "e4", "mate": None, "score_cp": 40}, {"san": "d4", "mate": None, "score_cp": 35}, 0.05).startswith("Close in value")
