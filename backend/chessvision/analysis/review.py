"""Engine-backed game review for imported PGN games, run as background jobs."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field

import chess

from ..chesscore.features import game_phase
from ..chesscore.notation import cp_for_graph, win_probability
from ..chesscore.tactics import line_motifs, material_points, move_motifs
from ..database import Repositories
from .classification import NEGATIVE, classify, game_accuracy, move_accuracy
from .commentary import describe_move
from .service import AnalysisBlocked, AnalysisService

log = logging.getLogger(__name__)

ONLINE_SITE_HINTS = ("chess.com", "lichess", "chess24", "playok", "chesskid")
# Bumped when the review format changes; older stored reviews are rebuilt (engine
# evaluations come from the cache, so this is fast).
REVIEW_VERSION = 2


class ReviewRefused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _white_win(res: dict) -> float:
    ev = res["evaluation"]
    if ev.get("white_mate") == 0:  # side to move is checkmated
        return ev.get("white_win_probability", 50.0)
    return win_probability(ev.get("white_cp"), ev.get("white_mate"))


def _pov(white_win: float, color: str) -> float:
    return white_win if color == "white" else 100.0 - white_win


def _cp_white(res: dict) -> int:
    ev = res["evaluation"]
    if ev.get("white_mate") == 0:
        return 1000 if ev.get("white_win_probability", 50) > 50 else -1000
    return cp_for_graph(ev.get("white_cp"), ev.get("white_mate"))


@dataclass
class ReviewJob:
    id: str
    game_id: int
    status: str = "queued"  # queued | running | complete | failed | blocked | cancelled
    done: int = 0
    total: int = 0
    message: str = ""
    review_id: int | None = None
    started: float = field(default_factory=time.time)
    task: asyncio.Task | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "game_id": self.game_id,
            "status": self.status,
            "done": self.done,
            "total": self.total,
            "message": self.message,
            "review_id": self.review_id,
            "elapsed_s": round(time.time() - self.started, 1),
        }


class ReviewService:
    def __init__(self, analysis: AnalysisService, repos: Repositories):
        self.analysis = analysis
        self.repos = repos
        self.jobs: dict[str, ReviewJob] = {}

    def review_config(self) -> dict:
        s = self.analysis.settings.get()
        return {"preset": "review", "depth": s.review_depth, "time_ms": s.review_time_ms, "multipv": 2}

    def check_game_allowed(self, game: dict) -> None:
        result = (game.get("result") or "*").strip()
        site = f"{game.get('site') or ''} {game.get('event') or ''}".lower()
        if result == "*" and any(h in site for h in ONLINE_SITE_HINTS):
            raise ReviewRefused(
                "unfinished_online_game",
                "This PGN is from an online site and has no result, so it may be a game in progress. "
                "Only completed games can be reviewed.",
            )

    # ------------------------------------------------------------------ jobs
    def start(self, game_id: int, force: bool = False) -> ReviewJob:
        game = self.repos.games.get(game_id)
        if game is None:
            raise KeyError(game_id)
        self.check_game_allowed(game)
        for j in self.jobs.values():
            if j.game_id == game_id and j.status in ("queued", "running"):
                return j
        job = ReviewJob(id=uuid.uuid4().hex[:12], game_id=game_id)
        self.jobs[job.id] = job
        job.task = asyncio.create_task(self._run(job, force), name=f"review-{job.id}")
        # Keep the job table bounded.
        if len(self.jobs) > 50:
            for jid in sorted(self.jobs, key=lambda k: self.jobs[k].started)[:-50]:
                if self.jobs[jid].status not in ("queued", "running"):
                    self.jobs.pop(jid, None)
        return job

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if job and job.task and not job.task.done():
            job.task.cancel()
            return True
        return False

    async def _run(self, job: ReviewJob, force: bool) -> None:
        try:
            job.status = "running"
            cfg = self.review_config()
            chash = self.analysis.config_hash(cfg) if self.analysis.engine.status.running else None
            if not force and chash:
                existing = self.repos.reviews.get(job.game_id, chash)
                if existing and existing["review"].get("version", 1) >= REVIEW_VERSION:
                    job.status, job.review_id, job.message = "complete", existing["id"], "Loaded saved review."
                    return
            review = await self.review_game(job.game_id, cfg, job)
            job.review_id = review["review_id"]
            job.status = "complete"
            job.message = "Review complete."
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.message = "Review cancelled."
        except AnalysisBlocked as exc:
            job.status = "blocked"
            job.message = exc.decision.get("message", "Blocked by the safety gate.")
        except Exception as exc:  # noqa: BLE001
            log.exception("review failed")
            job.status = "failed"
            job.message = f"Review failed: {exc}"

    # ------------------------------------------------------------------ core
    async def review_game(self, game_id: int, cfg: dict | None = None, job: ReviewJob | None = None) -> dict:
        from ..chesscore.pgn_io import parse_pgn

        game = self.repos.games.get(game_id)
        if game is None:
            raise KeyError(game_id)
        self.check_game_allowed(game)
        parsed = parse_pgn(game["pgn"])[0]
        cfg = cfg or self.review_config()
        moves = parsed["moves"]
        fens = [parsed["start_fen"]] + [m["fen_after"] for m in moves]
        if job:
            job.total = len(fens)

        results: list[dict] = []
        for i, fen in enumerate(fens):
            board = chess.Board(fen)
            decision = self.analysis.gate.check_analysis("review", board.board_fen())
            if not decision.allowed:
                raise AnalysisBlocked(decision.to_dict())
            res, _ = await self.analysis.engine_analysis(board, cfg)
            results.append(res)
            if job:
                job.done = i + 1

        history = [m["uci"] for m in moves]
        opening = self.analysis.book.identify(chess.Board(fens[-1]), history) if parsed["start_fen"] == chess.STARTING_FEN else None
        book_until = 0
        book_entries: dict[int, dict] = {}
        if parsed["start_fen"] == chess.STARTING_FEN:
            for m in moves:
                rows = self.repos.openings.by_epd(m["epd_after"])
                if rows:
                    book_until = m["ply"]
                    book_entries[m["ply"]] = max(rows, key=lambda r: r["ply_count"])
                else:
                    break

        out_moves = []
        stats = {c: {"loss": [], "cpl": [], "acc": []} for c in ("white", "black")}
        for i, m in enumerate(moves):
            before, after = results[i], results[i + 1]
            board = chess.Board(fens[i])
            color = m["color"]
            ww_before, ww_after = _white_win(before), _white_win(after)
            win_before, win_after = _pov(ww_before, color), _pov(ww_after, color)
            win_loss = max(0.0, win_before - win_after)
            cands = before["candidates"]
            best = cands[0] if cands else None
            played_is_best = bool(best and best["uci"] == m["uci"])
            # When the played move is one of the engine's own candidates, compare it with the
            # best move from that same search: comparing two separate searches can make the
            # engine's own first choice look like an error when a deeper idea is found later.
            played_cand = next((c for c in cands if c["uci"] == m["uci"]), None)
            if played_cand is not None and best is not None:
                win_loss = max(0.0, best["win_probability"] - played_cand["win_probability"])
            second_gap = None
            if len(cands) > 1:
                second_gap = max(0.0, cands[0]["win_probability"] - cands[1]["win_probability"])
            # Sacrifice test along the engine's line after the played move.
            mv = chess.Move.from_uci(m["uci"])
            mover = board.turn
            m0 = material_points(board, mover) - material_points(board, not mover)
            sac = 0
            after_board = board.copy(stack=False)
            after_board.push(mv)
            if after["candidates"]:
                line = [chess.Move.from_uci(u) for u in after["candidates"][0]["pv_uci"][:4]]
                b2 = after_board.copy(stack=False)
                worst = m0
                for lm in line:
                    if lm not in b2.legal_moves:
                        break
                    b2.push(lm)
                    worst = min(worst, material_points(b2, mover) - material_points(b2, not mover))
                end = material_points(b2, mover) - material_points(b2, not mover)
                # material given up and not immediately regained
                sac = max(0, m0 - worst) if end < m0 else 0
            # Was the engine's best move a forcing tactic?
            forcing = False
            best_motif = None
            if best and not played_is_best:
                lm = line_motifs(board, [chess.Move.from_uci(u) for u in best["pv_uci"]], max_plies=6)
                first_types = {t["type"] for p in lm["plies"][:1] for t in p["motifs"]}
                all_types = [t["type"] for p in lm["plies"] for t in p["motifs"] if p["side"] == ("white" if mover else "black")]
                if best["mate"] is not None and best["mate"] > 0:
                    forcing, best_motif = True, "missed_mate"
                elif first_types & {"check", "capture", "discovered_check", "double_check", "fork", "discovered_attack"} and lm["material_swing_for_side_to_move"] >= 2:
                    forcing = True
                    best_motif = "missed_" + next((t for t in ("fork", "discovered_attack", "discovered_check", "double_check", "check", "capture") if t in all_types), "tactic")
            best_vs_played = (best["win_probability"] - win_after) if best else 0.0
            reply_c = after["candidates"][0] if after["candidates"] else None
            allows_mate = bool(
                reply_c is not None
                and reply_c["mate"] is not None
                and reply_c["mate"] > 0
                and not (best is not None and best["mate"] is not None and best["mate"] < 0)
                and not played_is_best
            )
            prev_move = moves[i - 1] if i > 0 else None
            trivial = board.legal_moves.count() <= 2 or bool(
                prev_move
                and board.is_capture(mv)
                and chess.Move.from_uci(prev_move["uci"]).to_square == mv.to_square
                and chess.Board(fens[i - 1]).is_capture(chess.Move.from_uci(prev_move["uci"]))
            )
            category, missed = classify(
                win_loss=win_loss,
                played_is_best=played_is_best,
                second_best_gap=second_gap,
                sacrifice_points=sac,
                win_after_for_mover=win_after,
                win_before_for_mover=win_before,
                in_book=m["ply"] <= book_until,
                best_is_forcing_tactic=forcing,
                best_vs_played_gap=best_vs_played,
                allows_mate=allows_mate,
                trivial=trivial,
            )
            motif = None
            if category in NEGATIVE and after["candidates"]:
                reply = chess.Move.from_uci(after["candidates"][0]["uci"])
                rm = {t["type"] for t in move_motifs(after_board, reply)}
                reply_line = line_motifs(after_board, [chess.Move.from_uci(u) for u in after["candidates"][0]["pv_uci"]], 6)
                if after["candidates"][0]["mate"] is not None and after["candidates"][0]["mate"] > 0:
                    motif = "allowed_mate"
                elif "fork" in rm:
                    motif = "allowed_fork"
                elif reply_line["material_swing_for_side_to_move"] >= 2 and "capture" in rm:
                    motif = "hung_material"
                elif "discovered_attack" in rm or "discovered_check" in rm:
                    motif = "allowed_discovered_attack"
                elif reply_line["material_swing_for_side_to_move"] >= 2:
                    motif = "allowed_tactic"
                else:
                    motif = "positional"
            if missed and best_motif:
                motif = best_motif if motif in (None, "positional") else motif
            comment = describe_move(
                board=board,
                uci=m["uci"],
                category=category,
                missed=missed,
                before=before,
                after=after,
                second_gap=second_gap,
                book_entry=book_entries.get(m["ply"]),
                prev_category=out_moves[-1]["category"] if out_moves else None,
                prev_board=chess.Board(fens[i - 1]) if i > 0 else None,
            )
            cp_before = _cp_white(before) if color == "white" else -_cp_white(before)
            cp_after = _cp_white(after) if color == "white" else -_cp_white(after)
            cpl = max(0, cp_before - cp_after)
            acc = move_accuracy(win_loss)
            stats[color]["loss"].append(win_loss)
            stats[color]["cpl"].append(min(cpl, 1000))
            stats[color]["acc"].append(acc)
            out_moves.append(
                {
                    "ply": m["ply"],
                    "move_number": (m["ply"] + 1) // 2,
                    "color": color,
                    "san": m["san"],
                    "uci": m["uci"],
                    "fen_before": fens[i],
                    "fen_after": fens[i + 1],
                    "eval_before_text": before["evaluation"]["text"],
                    "eval_after_text": after["evaluation"]["text"],
                    "white_cp_after": _cp_white(after),
                    "white_win_after": round(ww_after, 1),
                    "win_loss": round(win_loss, 1),
                    "cpl": int(min(cpl, 1000)),
                    "accuracy": round(acc, 1),
                    "category": category,
                    "missed_tactic": missed,
                    "motif": motif,
                    "best_san": best["san"] if best else None,
                    "best_uci": best["uci"] if best else None,
                    "best_line_san": best["pv_san"][:8] if best else [],
                    "best_eval_text": best["eval_text"] if best else None,
                    "stakes": round(second_gap or 0.0, 1),
                    "comment": comment,
                    "reply_san": after["candidates"][0]["san"] if after["candidates"] else None,
                    "reply_uci": after["candidates"][0]["uci"] if after["candidates"] else None,
                    "phase": game_phase(board),
                }
            )

        def _side(c: str) -> dict:
            s = stats[c]
            n = len(s["acc"]) or 1
            counts = {k: sum(1 for x in out_moves if x["color"] == c and x["category"] == k) for k in ("brilliant", "strong", "best", "excellent", "good", "book", "inaccuracy", "mistake", "blunder")}
            counts["missed_tactic"] = sum(1 for x in out_moves if x["color"] == c and x["missed_tactic"])
            return {
                "accuracy": accuracy[c],
                "mean_move_accuracy": round(sum(s["acc"]) / n, 1) if s["acc"] else None,
                "acpl": round(sum(s["cpl"]) / n, 1) if s["cpl"] else None,
                "avg_win_loss": round(sum(s["loss"]) / n, 2) if s["loss"] else None,
                "counts": counts,
            }

        accuracy = game_accuracy(
            [round(_white_win(r), 2) for r in results], first_mover_white=chess.Board(fens[0]).turn == chess.WHITE
        )
        graph = [{"ply": 0, "white_cp": _cp_white(results[0]), "white_win": round(_white_win(results[0]), 1)}] + [
            {"ply": mm["ply"], "white_cp": mm["white_cp_after"], "white_win": mm["white_win_after"]} for mm in out_moves
        ]
        swings = []
        for k in range(1, len(graph)):
            d = graph[k]["white_win"] - graph[k - 1]["white_win"]
            if abs(d) >= 15:
                mm = out_moves[k - 1]
                swings.append({"ply": mm["ply"], "san": mm["san"], "color": mm["color"], "swing": round(d, 1), "category": mm["category"]})
        swings.sort(key=lambda s: -abs(s["swing"]))
        phases = {}
        for ph in ("opening", "middlegame", "endgame"):
            ms = [x for x in out_moves if x["phase"] == ph]
            if ms:
                phases[ph] = {
                    "plies": [ms[0]["ply"], ms[-1]["ply"]],
                    "white_avg_loss": round(sum(x["win_loss"] for x in ms if x["color"] == "white") / max(1, sum(1 for x in ms if x["color"] == "white")), 1),
                    "black_avg_loss": round(sum(x["win_loss"] for x in ms if x["color"] == "black") / max(1, sum(1 for x in ms if x["color"] == "black")), 1),
                }
        review = {
            "version": REVIEW_VERSION,
            "game_id": game_id,
            "config": cfg,
            "engine": self.analysis.engine.name,
            "summary": {"white": _side("white"), "black": _side("black")},
            "moves": out_moves,
            "graph": graph,
            "critical_moments": swings[:6],
            "phases": phases,
            "opening": {k: opening[k] for k in ("eco", "name", "family", "variation", "left_book_at_ply")} if opening else None,
            "book_until_ply": book_until,
            "result": game.get("result"),
            "start_fen": parsed["start_fen"],
            "final_eval_text": results[-1]["evaluation"]["text"],
        }
        if opening:
            self.repos.games.update_opening(game_id, opening["eco"], opening["name"])
        classifications = []
        for mm in out_moves:
            if mm["category"] not in ("best", "excellent", "good", "book"):
                classifications.append({"ply": mm["ply"], "color": mm["color"], "category": mm["category"], "win_loss": mm["win_loss"], "motif": mm["motif"]})
            if mm["missed_tactic"]:
                classifications.append({"ply": mm["ply"], "color": mm["color"], "category": "missed_tactic", "win_loss": mm["win_loss"], "motif": mm["motif"]})
        chash = self.analysis.config_hash(cfg)
        rid = self.repos.reviews.put(game_id=game_id, config_hash=chash, review=review, classifications=classifications)
        review["review_id"] = rid
        return review
