"""Position analysis orchestration: safety gate -> engine (cached) -> facts."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import OrderedDict
from typing import Awaitable, Callable

import chess

from ..chesscore.features import position_breakdown
from ..chesscore.notation import format_eval
from ..chesscore.position import game_state, parse_fen, position_key, side_name
from ..chesscore.tactics import line_motifs, move_motifs, tactical_report
from ..database import Repositories, dumps
from ..engine.manager import EngineManager
from ..engine.results import build_engine_result, terminal_result
from ..openings import OpeningBook
from ..safety.gate import SafetyGate
from ..settings_service import SettingsService

log = logging.getLogger(__name__)

ProgressFn = Callable[[dict], Awaitable[None]]


class AnalysisBlocked(Exception):
    def __init__(self, decision: dict):
        super().__init__(decision.get("message", "blocked"))
        self.decision = decision


class AnalysisService:
    MEM_CACHE_SIZE = 512

    def __init__(
        self,
        engine: EngineManager,
        repos: Repositories,
        settings: SettingsService,
        gate: SafetyGate,
        book: OpeningBook,
    ):
        self.engine = engine
        self.repos = repos
        self.settings = settings
        self.gate = gate
        self.book = book
        self._mem: "OrderedDict[tuple[str, str], dict]" = OrderedDict()
        self._inflight: dict[tuple[str, str], asyncio.Future] = {}
        self.stats = {"engine_runs": 0, "cache_hits_memory": 0, "cache_hits_db": 0}

    # ------------------------------------------------------------------ configuration
    def resolve_config(
        self, preset: str | None = None, depth: int | None = None, time_ms: int | None = None, multipv: int | None = None
    ) -> dict:
        s = self.settings.get()
        name = preset or s.preset
        if name not in s.presets:
            raise ValueError(f"unknown preset '{name}'")
        p = s.presets[name]
        return {
            "preset": name if depth is None and time_ms is None else "custom",
            "depth": int(depth if depth is not None else p.depth),
            "time_ms": int(time_ms if time_ms is not None else p.time_ms),
            "multipv": int(multipv if multipv is not None else s.multipv),
        }

    def config_hash(self, cfg: dict) -> str:
        key = f"{self.engine.name}|d{cfg['depth']}|t{cfg['time_ms']}|m{cfg['multipv']}"
        return hashlib.sha1(key.encode()).hexdigest()[:20]

    # ------------------------------------------------------------------ engine with cache
    async def engine_analysis(
        self, board: chess.Board, cfg: dict, on_progress: ProgressFn | None = None
    ) -> tuple[dict, bool]:
        if board.is_game_over():
            return terminal_result(board, self.engine.name, cfg["preset"]), False
        await self.engine.start()  # ensures engine name is known before hashing
        epd = position_key(board)
        chash = self.config_hash(cfg)
        key = (epd, chash)
        if key in self._mem:
            self._mem.move_to_end(key)
            self.stats["cache_hits_memory"] += 1
            return self._fresh(self._mem[key], board, cfg), True
        stored = self.repos.evals.get(epd, chash)
        if stored is not None:
            self.stats["cache_hits_db"] += 1
            self._remember(key, stored)
            return self._fresh(stored, board, cfg), True
        # Coalesce identical concurrent requests into one engine search.
        if key in self._inflight:
            result = await asyncio.shield(self._inflight[key])
            return self._fresh(result, board, cfg), True
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            progress_cb = None
            if on_progress is not None:

                async def progress_cb(infos, elapsed):
                    partial = build_engine_result(
                        board, infos, elapsed=elapsed, engine_name=self.engine.name, preset=cfg["preset"],
                        depth_limit=cfg["depth"], time_limit_ms=cfg["time_ms"],
                    )
                    await on_progress(partial)

            infos, elapsed = await self.engine.analyse(
                board, depth=cfg["depth"], time_ms=cfg["time_ms"], multipv=cfg["multipv"], on_progress=progress_cb
            )
            self.stats["engine_runs"] += 1
            result = build_engine_result(
                board, infos, elapsed=elapsed, engine_name=self.engine.name, preset=cfg["preset"],
                depth_limit=cfg["depth"], time_limit_ms=cfg["time_ms"],
            )
            best = result["best_move"]
            self.repos.evals.put(
                epd=epd,
                fen=board.fen(),
                config_hash=chash,
                engine_name=self.engine.name,
                depth=result["depth"],
                multipv=cfg["multipv"],
                score_cp=best["white_cp"] if best else None,
                mate=best["white_mate"] if best else None,
                best_move_uci=best["uci"] if best else None,
                result=result,
            )
            self._remember(key, result)
            fut.set_result(result)
            return result, False
        except BaseException as exc:
            if not fut.done():
                fut.set_exception(exc)
                fut.exception()  # mark retrieved
            raise
        finally:
            self._inflight.pop(key, None)

    def _remember(self, key, result: dict) -> None:
        self._mem[key] = result
        self._mem.move_to_end(key)
        while len(self._mem) > self.MEM_CACHE_SIZE:
            self._mem.popitem(last=False)

    @staticmethod
    def _fresh(result: dict, board: chess.Board, cfg: dict) -> dict:
        """Cached results are keyed by EPD; restore this request's full FEN and preset label."""
        r = dict(result)
        r["fen"] = board.fen()
        r["preset"] = cfg["preset"]
        return r

    # ------------------------------------------------------------------ threats
    async def threats(self, board: chess.Board, current_eval: dict) -> dict | None:
        """What the opponent would play if it were their move (null-move probe)."""
        if board.is_check() or board.is_game_over():
            return None
        probe = board.copy(stack=False)
        probe.push(chess.Move.null())
        probe = probe.copy(stack=False)  # send a plain FEN; UCI has no null-move history
        probe.ep_square = None
        if not probe.is_valid() or probe.is_game_over():
            return None
        cfg = {"preset": "threat", "depth": 10, "time_ms": 300, "multipv": 1}
        res, _ = await self.engine_analysis(probe, cfg)
        best = res.get("best_move")
        if not best:
            return None
        mover = board.turn
        # Evaluate from the side to move in the real position.
        threat_cp = -best["score_cp"] if best["score_cp"] is not None else None
        threat_mate = -best["mate"] if best["mate"] is not None else None
        cur_cp = current_eval.get("white_cp")
        cur_cp_pov = None if cur_cp is None else (cur_cp if mover == chess.WHITE else -cur_cp)
        swing = None
        if threat_cp is not None and cur_cp_pov is not None:
            swing = cur_cp_pov - threat_cp
        move = chess.Move.from_uci(best["uci"])
        significant = (threat_mate is not None and threat_mate < 0) or (swing is not None and swing >= 150)
        return {
            "by": side_name(not mover),
            "move_san": best["san"],
            "move_uci": best["uci"],
            "line_san": best["pv_san"][:6],
            "eval_if_ignored": format_eval(threat_cp, threat_mate),
            "swing_cp": swing,
            "significant": significant,
            "mate_threat": threat_mate is not None and threat_mate < 0,
            "motifs": move_motifs(probe, move),
            "explanation": (
                f"If {side_name(mover)} passed, {side_name(not mover)} would play {best['san']}"
                + (f" (evaluation {format_eval(threat_cp, threat_mate)} for {side_name(mover)})")
            ),
        }

    # ------------------------------------------------------------------ full analysis
    async def analyze(
        self,
        fen: str,
        *,
        source: str,
        preset: str | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int | None = None,
        history_uci: list[str] | None = None,
        include_threats: bool | None = None,
        on_progress: ProgressFn | None = None,
    ) -> dict:
        board = parse_fen(fen)
        decision = self.gate.check_analysis(source, board.board_fen())
        if not decision.allowed:
            raise AnalysisBlocked(decision.to_dict())
        cfg = self.resolve_config(preset, depth, time_ms, multipv)
        engine, cached = await self.engine_analysis(board, cfg, on_progress)

        # Re-check after the (possibly long) search: a live game may have started meanwhile.
        decision = self.gate.check_analysis(source, board.board_fen())
        if not decision.allowed:
            raise AnalysisBlocked(decision.to_dict())

        want_threats = self.settings.get().detect_threats if include_threats is None else include_threats
        threats = await self.threats(board, engine["evaluation"]) if want_threats else None
        candidate_lines = []
        for c in engine["candidates"]:
            moves = [chess.Move.from_uci(u) for u in c["pv_uci"]]
            candidate_lines.append({"san": c["san"], **line_motifs(board, moves, max_plies=8)})
        opening = self.book.identify(board, history_uci)
        result = {
            "status": "ok",
            "fen": board.fen(),
            "epd": position_key(board),
            "source": source,
            "safety": decision.to_dict(),
            "engine": engine,
            "cached": cached,
            "config": cfg,
            "game_state": game_state(board),
            "breakdown": position_breakdown(board),
            "tactics": {**tactical_report(board), "candidate_lines": candidate_lines, "threat": threats},
            "opening": opening,
        }
        result["analysis_hash"] = hashlib.sha256(
            dumps({"fen": board.fen(), "cands": [(c["uci"], c["eval_text"], c["pv_uci"][:8]) for c in engine["candidates"]]}).encode()
        ).hexdigest()[:32]
        return result
