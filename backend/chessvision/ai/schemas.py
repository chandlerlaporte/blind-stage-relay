"""Structured-output contracts for Claude.

The JSON schemas are passed to the API via ``output_config.format`` and the
Pydantic models re-validate every response before it reaches the UI.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": required if required is not None else list(props.keys()),
        "additionalProperties": False,
    }


_STR = {"type": "string"}
_STR_LIST = {"type": "array", "items": _STR}
_NULLABLE_STR = {"type": ["string", "null"]}

POSITION_SCHEMA = _obj(
    {
        "summary": _STR,
        "best_move": _obj({"san": _STR, "why_best": _STR}),
        "strategic_purpose": _STR,
        "tactical_ideas": {"type": "array", "items": _obj({"motif": _STR, "description": _STR})},
        "opponent_response": _obj({"san": _NULLABLE_STR, "explanation": _STR}),
        "alternatives": {
            "type": "array",
            "items": _obj({"san": _STR, "assessment": _STR, "compared_to_best": _STR}),
        },
        "candidate_details": {
            "type": "array",
            "items": _obj(
                {
                    "san": _STR,
                    "strategic_purpose": _STR,
                    "tactical_consequences": _STR,
                    "advantages": _STR_LIST,
                    "disadvantages": _STR_LIST,
                }
            ),
        },
        "long_term_plan": _STR,
        "weaknesses": {
            "type": "array",
            "items": _obj({"side": {"type": "string", "enum": ["white", "black"]}, "description": _STR}),
        },
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "uncertainty_notes": _STR_LIST,
    }
)

REVIEW_SCHEMA = _obj(
    {
        "overview": _STR,
        "strongest_moments": {"type": "array", "items": _obj({"ply": {"type": "integer"}, "san": _STR, "explanation": _STR})},
        "key_mistakes": {"type": "array", "items": _obj({"ply": {"type": "integer"}, "san": _STR, "better": _NULLABLE_STR, "explanation": _STR})},
        "missed_opportunities": {"type": "array", "items": _obj({"ply": {"type": "integer"}, "missed": _STR, "explanation": _STR})},
        "opening_observations": _STR,
        "middlegame_observations": _STR,
        "endgame_observations": _STR,
        "learning_topics": _STR_LIST,
        "uncertainty_notes": _STR_LIST,
    }
)


class BestMove(BaseModel):
    san: str
    why_best: str


class TacticalIdea(BaseModel):
    motif: str
    description: str


class OpponentResponse(BaseModel):
    san: str | None
    explanation: str


class Alternative(BaseModel):
    san: str
    assessment: str
    compared_to_best: str


class CandidateDetail(BaseModel):
    san: str
    strategic_purpose: str
    tactical_consequences: str
    advantages: list[str]
    disadvantages: list[str]


class Weakness(BaseModel):
    side: Literal["white", "black"]
    description: str


class PositionExplanation(BaseModel):
    summary: str = Field(max_length=2000)
    best_move: BestMove
    strategic_purpose: str
    tactical_ideas: list[TacticalIdea]
    opponent_response: OpponentResponse
    alternatives: list[Alternative]
    candidate_details: list[CandidateDetail]
    long_term_plan: str
    weaknesses: list[Weakness]
    confidence: Literal["high", "medium", "low"]
    uncertainty_notes: list[str]


class Moment(BaseModel):
    ply: int
    san: str
    explanation: str


class MistakeNote(BaseModel):
    ply: int
    san: str
    better: str | None
    explanation: str


class MissedNote(BaseModel):
    ply: int
    missed: str
    explanation: str


class GameReviewExplanation(BaseModel):
    overview: str
    strongest_moments: list[Moment]
    key_mistakes: list[MistakeNote]
    missed_opportunities: list[MissedNote]
    opening_observations: str
    middlegame_observations: str
    endgame_observations: str
    learning_topics: list[str]
    uncertainty_notes: list[str]
