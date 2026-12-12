"""Request bodies. Every string has a length limit; unknown fields are rejected."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


FenStr = Field(min_length=3, max_length=120)
UciList = Field(default=None, max_length=1200)


class FenBody(Strict):
    fen: str = FenStr


class MoveBody(Strict):
    fen: str = FenStr
    move: str = Field(min_length=2, max_length=12)


class AnalyzeBody(Strict):
    fen: str = FenStr
    source: Literal["manual", "pgn", "offline", "screen", "image", "demo"] = "manual"
    preset: Literal["quick", "balanced", "deep"] | None = None
    depth: int | None = Field(default=None, ge=1, le=60)
    time_ms: int | None = Field(default=None, ge=50, le=120_000)
    multipv: int | None = Field(default=None, ge=1, le=5)
    history_uci: list[str] | None = UciList
    include_threats: bool | None = None
    request_id: str | None = Field(default=None, max_length=64)


class ExplainBody(AnalyzeBody):
    history_san: list[str] | None = UciList
    force_offline: bool = False


class IdentifyBody(Strict):
    fen: str = FenStr
    history_uci: list[str] | None = UciList


class Region(Strict):
    left: int = Field(ge=-100_000, le=100_000)
    top: int = Field(ge=-100_000, le=100_000)
    width: int = Field(ge=64, le=16_384)
    height: int = Field(ge=64, le=16_384)


class RegionBody(Strict):
    region: Region


class ImageBody(Strict):
    image: str = Field(min_length=20, max_length=21_000_000)  # data URL or base64


class CalibrateBody(Strict):
    name: str = Field(min_length=1, max_length=64)
    orientation: Literal["auto", "white", "black"] = "auto"
    region: Region | None = None
    image: str | None = Field(default=None, max_length=21_000_000)


class PgnImportBody(Strict):
    pgn: str = Field(min_length=1, max_length=5_000_000)
    source: Literal["pgn", "file", "paste", "sample"] = "pgn"


class OnlineImportBody(Strict):
    site: Literal["chesscom", "lichess"]
    username: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]{2,30}$")
    max_games: int = Field(10, ge=1, le=50)


class ReviewBody(Strict):
    force: bool = False


class ExplainReviewBody(Strict):
    force_offline: bool = False


class CredentialBody(Strict):
    anthropic_api_key: str | None = Field(default=None, max_length=400)


class SafetyKeywordsBody(Strict):
    keywords: list[str] = Field(max_length=50)
