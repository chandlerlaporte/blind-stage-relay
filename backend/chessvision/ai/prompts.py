"""Prompt construction for the Claude analyst.

The system prompts are constant strings (prompt-cache friendly); all
position-specific data goes into the user message as JSON facts.
"""

from __future__ import annotations

import json

POSITION_PROMPT_VERSION = "position-v1"
REVIEW_PROMPT_VERSION = "review-v1"

POSITION_SYSTEM = """You are the explanation layer of ChessVision AI, a chess study tool. You write like an \
experienced grandmaster coaching a club player: concrete, honest, and focused on ideas the student can reuse.

Ground rules:
- Stockfish is the only source of truth for evaluations and best moves. You receive its output as FACTS. \
Never contradict it, never invent evaluations, and never claim a move is best unless FACTS rank it first.
- Only mention concrete moves that appear in FACTS (engine lines, the threat line, opening continuations, \
the game history) or that are legal moves you are certain about in the given FEN. Prefer the supplied lines.
- Tactical motifs (pins, forks, discovered attacks, hanging pieces, checks) must come from the FACTS \
"tactics" section or be directly visible in the supplied lines. Do not invent combinations.
- If the facts are insufficient to explain something (for example a quiet engine preference with a small \
evaluation gap), say so plainly and add an entry to uncertainty_notes instead of guessing. Set confidence \
to "low" when the engine depth is shallow or candidate evaluations are within 0.15 pawns of each other.
- best_move.san must equal the engine's top candidate SAN exactly. alternatives must cover the engine's \
second and third candidates (when present), in order. candidate_details must cover every engine candidate, \
in engine order, with SAN exactly as given.
- opponent_response.san must be the second move of the best line when one exists, otherwise null.
- Write evaluations as the FACTS do (e.g. +0.45 means White is better by about half a pawn).
- Keep each text field to 1-4 sentences. Address the student directly where natural. No markdown."""

REVIEW_SYSTEM = """You are the game-review coach in ChessVision AI. You write like an experienced grandmaster \
reviewing a student's game: clear, encouraging, specific.

Ground rules:
- The engine review in FACTS is the source of truth. Only discuss moves, plies and evaluation swings that \
appear there. Never invent moves, tactics or evaluations.
- strongest_moments: up to three moves from FACTS classified as brilliant, strong or best in critical \
positions (largest evaluation stakes). Use the given ply numbers and SAN.
- key_mistakes: up to three of the most costly moves classified as blunder, mistake or inaccuracy, with the \
engine's better move from FACTS in "better".
- missed_opportunities: moves classified as missed tactics in FACTS; leave the list empty if there are none.
- Opening/middlegame/endgame observations: base them on the opening data, phase evaluations and the \
classified moves. If a phase did not occur (e.g. no endgame), say so.
- learning_topics: 3-6 concrete study topics justified by the mistakes in FACTS.
- If FACTS are too thin for a section, say so and record it in uncertainty_notes. No markdown."""


def position_user_message(facts: dict) -> str:
    return (
        "Explain this position for the student. Respond with the JSON object only.\n\nFACTS:\n"
        + json.dumps(facts, ensure_ascii=False, indent=1)
    )


def review_user_message(facts: dict) -> str:
    return (
        "Write the final review of this game. Respond with the JSON object only.\n\nFACTS:\n"
        + json.dumps(facts, ensure_ascii=False, indent=1)
    )


def correction_message(errors: list[str]) -> str:
    return (
        "Your previous answer did not match the engine facts:\n- "
        + "\n- ".join(errors)
        + "\nReturn the corrected JSON object, keeping every field consistent with FACTS."
    )


def position_facts(analysis: dict, history_san: list[str] | None = None) -> dict:
    """Compact, deterministic fact sheet derived from a backend analysis result."""
    eng = analysis["engine"]
    bd = analysis["breakdown"]
    tac = analysis["tactics"]
    cands = []
    for c in eng["candidates"]:
        cands.append(
            {
                "rank": c["rank"],
                "san": c["san"],
                "uci": c["uci"],
                "eval_for_side_to_move": c["eval_text"],
                "eval_white_pov": c["white_eval_text"],
                "line": c["pv_san"][:10],
            }
        )
    lines = {cl["san"]: [{"ply": p["ply"], "san": p["san"], "motifs": [m["type"] for m in p["motifs"]]} for p in cl["plies"]] for cl in tac.get("candidate_lines", [])}
    swings = {cl["san"]: cl["material_swing_for_side_to_move"] for cl in tac.get("candidate_lines", [])}
    opening = analysis.get("opening")
    facts = {
        "fen": analysis["fen"],
        "side_to_move": eng["side_to_move"],
        "phase": bd["phase"],
        "engine": {
            "name": eng["engine"],
            "depth": eng["depth"],
            "evaluation_white_pov": eng["evaluation"]["text"],
            "candidates": cands,
            "line_motifs": lines,
            "material_swing_within_line": swings,
        },
        "material": {"balance_white_minus_black": bd["material"]["balance"], "notes": bd["material"]["notes"]},
        "king_safety": {
            side: {"score_0_100": bd["king_safety"][side]["score"], "notes": bd["king_safety"][side].get("notes", [])}
            for side in ("white", "black")
        },
        "piece_activity": bd["piece_activity"]["notes"],
        "pawn_structure": {side: {k: bd["pawn_structure"][side][k] for k in ("passed", "isolated", "doubled_files", "backward")} for side in ("white", "black")},
        "center_control": bd["center_control"]["notes"],
        "tactics": {
            "hanging_pieces": tac["hanging"],
            "pins": tac["pins"],
            "skewers": tac["skewers"],
            "checks_available_to_side_to_move": tac["checks_available"],
            "threat_if_side_to_move_passed": tac.get("threat"),
        },
        "game_state": analysis.get("game_state"),
        "opening": (
            {k: opening.get(k) for k in ("eco", "name", "in_book", "strategic_ideas", "tactical_themes")}
            | {"continuations": [c["san"] for c in opening.get("continuations", [])]}
            if opening
            else None
        ),
        "previous_moves_san": (history_san or [])[-16:],
    }
    return facts


def review_facts(review: dict, game: dict) -> dict:
    moves = []
    for m in review["moves"]:
        entry = {
            "ply": m["ply"],
            "move": f"{(m['ply'] + 1) // 2}{'.' if m['color'] == 'white' else '...'} {m['san']}",
            "color": m["color"],
            "eval_after_white_pov": m["eval_after_text"],
            "win_pct_loss": m["win_loss"],
        }
        if m.get("category") not in (None, "good", "book", "best"):
            entry["category"] = m["category"]
            entry["engine_best"] = m.get("best_san")
            entry["engine_line"] = m.get("best_line_san", [])[:6]
        if m.get("motif"):
            entry["motif"] = m["motif"]
        moves.append(entry)
    return {
        "players": {"white": game.get("white"), "black": game.get("black")},
        "result": game.get("result"),
        "opening": review.get("opening"),
        "summary": review["summary"],
        "phases": review.get("phases"),
        "critical_moments": review.get("critical_moments", []),
        "moves": moves,
    }
