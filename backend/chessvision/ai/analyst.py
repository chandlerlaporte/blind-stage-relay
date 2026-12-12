"""Claude strategic analyst: cached, validated, structured explanations."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any, Callable

import anthropic

from ..database import Repositories, dumps
from ..settings_service import SettingsService
from . import prompts
from .offline_explainer import explain_position_offline, explain_review_offline
from .schemas import POSITION_SCHEMA, REVIEW_SCHEMA
from .validation import validate_position_explanation, validate_review_explanation

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AIError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class ClaudeAnalyst:
    def __init__(
        self,
        repos: Repositories,
        settings: SettingsService,
        key_provider: Callable[[], str | None],
        client_factory: Callable[[str], Any] | None = None,
    ):
        self.repos = repos
        self.settings = settings
        self.key_provider = key_provider
        self.client_factory = client_factory or (lambda key: anthropic.AsyncAnthropic(api_key=key, timeout=180.0, max_retries=2))
        self._client = None
        self._client_key: str | None = None
        self._inflight: dict[str, asyncio.Future] = {}
        self.last_error: dict | None = None
        self.calls = 0

    # ------------------------------------------------------------------ availability
    def availability(self) -> dict:
        s = self.settings.get()
        if not s.claude_enabled:
            return {"available": False, "reason": "disabled", "message": "Claude explanations are turned off in Settings."}
        if not self.key_provider():
            return {"available": False, "reason": "no_api_key", "message": "No Claude API key is configured (demo mode)."}
        return {"available": True, "reason": None, "model": s.claude_model, "last_error": self.last_error}

    def _get_client(self):
        key = self.key_provider()
        if not key:
            raise AIError("no_api_key", "No Claude API key is configured.")
        if self._client is None or key != self._client_key:
            self._client = self.client_factory(key)
            self._client_key = key
        return self._client

    # ------------------------------------------------------------------ API call
    async def _call(self, system: str, messages: list[dict], schema: dict) -> tuple[dict, Any]:
        s = self.settings.get()
        client = self._get_client()
        try:
            resp = await client.beta.messages.create(
                model=s.claude_model,
                max_tokens=16000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={"format": {"type": "json_schema", "schema": schema}, "effort": s.claude_effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise AIError("invalid_api_key", "The Claude API key was rejected.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise AIError("permission_denied", "The API key does not have access to this model.") from exc
        except anthropic.NotFoundError as exc:
            raise AIError("model_not_found", f"Model '{s.claude_model}' was not found.") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("rate_limited", "Claude rate limit reached; try again shortly.", retryable=True) from exc
        except anthropic.BadRequestError as exc:
            raise AIError("bad_request", f"Claude rejected the request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise AIError("api_error", f"Claude API error ({exc.status_code}).", retryable=exc.status_code >= 500) from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("connection_error", "Could not reach the Claude API (offline?).", retryable=True) from exc
        self.calls += 1
        if resp.stop_reason == "refusal":
            raise AIError("refusal", "Claude declined to answer this request.")
        if resp.stop_reason == "max_tokens":
            raise AIError("truncated", "Claude's answer was cut off.", retryable=True)
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
        if not text:
            raise AIError("empty", "Claude returned no text.")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AIError("invalid_json", "Claude returned malformed JSON.") from exc
        return data, resp

    @staticmethod
    def _usage(resp: Any) -> dict:
        u = getattr(resp, "usage", None)
        return {
            "input_tokens": getattr(u, "input_tokens", None),
            "output_tokens": getattr(u, "output_tokens", None),
            "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", None),
            "model": getattr(resp, "model", None),
        }

    async def _coalesced(self, key: str, factory):
        if key in self._inflight:
            return await asyncio.shield(self._inflight[key])
        fut = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            result = await factory()
            fut.set_result(result)
            return result
        except BaseException as exc:
            fut.set_exception(exc)
            fut.exception()
            raise
        finally:
            self._inflight.pop(key, None)

    # ------------------------------------------------------------------ position
    async def explain_position(self, analysis: dict, history_san: list[str] | None = None, force_offline: bool = False) -> dict:
        facts = prompts.position_facts(analysis, history_san)
        subject = hashlib.sha256(dumps(facts).encode()).hexdigest()
        s = self.settings.get()
        avail = self.availability()
        if force_offline or not avail["available"]:
            return self._offline_position(analysis, avail.get("reason") or "offline_requested", avail.get("message"))
        if not analysis["engine"]["candidates"]:
            return self._offline_position(analysis, "no_candidates", "No engine moves to explain.")

        cached = self.repos.explanations.get("position", subject, s.claude_model, prompts.POSITION_PROMPT_VERSION)
        if cached and cached["validation"].get("valid"):
            return {"status": "ok", "generator": "claude", "cached": True, "model": s.claude_model, "explanation": cached["response"], "validation": cached["validation"]}

        async def run():
            messages: list[dict] = [{"role": "user", "content": prompts.position_user_message(facts)}]
            data, resp = await self._call(prompts.POSITION_SYSTEM, messages, POSITION_SCHEMA)
            validation = validate_position_explanation(data, analysis, history_san)
            if not validation["valid"]:
                log.info("Claude answer failed validation, retrying once: %s", validation["errors"])
                messages.append({"role": "assistant", "content": resp.content})
                messages.append({"role": "user", "content": prompts.correction_message(validation["errors"])})
                data2, resp2 = await self._call(prompts.POSITION_SYSTEM, messages, POSITION_SCHEMA)
                validation2 = validate_position_explanation(data2, analysis, history_san)
                if validation2["valid"] or len(validation2["errors"]) < len(validation["errors"]):
                    data, resp, validation = data2, resp2, validation2
            usage = self._usage(resp)
            self.repos.explanations.put(
                kind="position",
                subject_hash=subject,
                model=s.claude_model,
                prompt_version=prompts.POSITION_PROMPT_VERSION,
                response=data,
                validation=validation,
                epd=analysis.get("epd"),
                fen=analysis.get("fen"),
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
            )
            return {"status": "ok" if validation["valid"] else "unverified", "generator": "claude", "cached": False, "model": usage["model"] or s.claude_model, "explanation": data, "validation": validation, "usage": usage}

        try:
            result = await self._coalesced(f"pos:{subject}", run)
            self.last_error = None
            return result
        except AIError as exc:
            self.last_error = {"code": exc.code, "message": exc.message}
            log.warning("Claude explanation failed (%s): %s", exc.code, exc.message)
            return self._offline_position(analysis, exc.code, exc.message)

    def _offline_position(self, analysis: dict, reason: str, message: str | None) -> dict:
        return {
            "status": "fallback",
            "generator": "offline",
            "cached": False,
            "model": None,
            "fallback_reason": reason,
            "fallback_message": message,
            "explanation": explain_position_offline(analysis),
            "validation": {"valid": True, "errors": [], "warnings": [], "unverified_moves": []},
        }

    # ------------------------------------------------------------------ game review
    async def explain_review(self, review: dict, game: dict, force_offline: bool = False) -> dict:
        facts = prompts.review_facts(review, game)
        subject = hashlib.sha256(dumps(facts).encode()).hexdigest()
        s = self.settings.get()
        avail = self.availability()
        if force_offline or not avail["available"]:
            return {"status": "fallback", "generator": "offline", "fallback_reason": avail.get("reason") or "offline_requested", "fallback_message": avail.get("message"), "explanation": explain_review_offline(review), "validation": {"valid": True, "errors": [], "warnings": []}}
        cached = self.repos.explanations.get("game_review", subject, s.claude_model, prompts.REVIEW_PROMPT_VERSION)
        if cached and cached["validation"].get("valid"):
            return {"status": "ok", "generator": "claude", "cached": True, "model": s.claude_model, "explanation": cached["response"], "validation": cached["validation"]}

        async def run():
            messages: list[dict] = [{"role": "user", "content": prompts.review_user_message(facts)}]
            data, resp = await self._call(prompts.REVIEW_SYSTEM, messages, REVIEW_SCHEMA)
            validation = validate_review_explanation(data, review)
            if not validation["valid"]:
                messages.append({"role": "assistant", "content": resp.content})
                messages.append({"role": "user", "content": prompts.correction_message(validation["errors"])})
                data2, resp2 = await self._call(prompts.REVIEW_SYSTEM, messages, REVIEW_SCHEMA)
                validation2 = validate_review_explanation(data2, review)
                if validation2["valid"] or len(validation2["errors"]) < len(validation["errors"]):
                    data, resp, validation = data2, resp2, validation2
            usage = self._usage(resp)
            self.repos.explanations.put(
                kind="game_review", subject_hash=subject, model=s.claude_model, prompt_version=prompts.REVIEW_PROMPT_VERSION,
                response=data, validation=validation, input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
            )
            return {"status": "ok" if validation["valid"] else "unverified", "generator": "claude", "cached": False, "model": usage["model"] or s.claude_model, "explanation": data, "validation": validation, "usage": usage}

        try:
            result = await self._coalesced(f"rev:{subject}", run)
            self.last_error = None
            return result
        except AIError as exc:
            self.last_error = {"code": exc.code, "message": exc.message}
            return {"status": "fallback", "generator": "offline", "fallback_reason": exc.code, "fallback_message": exc.message, "explanation": explain_review_offline(review), "validation": {"valid": True, "errors": [], "warnings": []}}

    async def test_connection(self) -> dict:
        """Tiny request used by the setup wizard to verify the key."""
        s = self.settings.get()
        client = self._get_client()
        try:
            resp = await client.messages.create(
                model=s.claude_model,
                max_tokens=64,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": "Reply with the single word: ready"}],
            )
        except anthropic.AuthenticationError:
            return {"ok": False, "code": "invalid_api_key", "message": "The API key was rejected."}
        except anthropic.APIConnectionError:
            return {"ok": False, "code": "connection_error", "message": "Could not reach the Claude API."}
        except anthropic.APIStatusError as exc:
            return {"ok": False, "code": "api_error", "message": f"API error {exc.status_code}: {exc.message}"}
        return {"ok": True, "model": resp.model}
