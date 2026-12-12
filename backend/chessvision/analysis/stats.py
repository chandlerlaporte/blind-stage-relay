"""Aggregate statistics over completed game reviews."""

from __future__ import annotations

from collections import Counter, defaultdict

from ..database import Repositories

MOTIF_LABELS = {
    "allowed_fork": "Allowed a fork",
    "hung_material": "Left material hanging",
    "allowed_mate": "Allowed a mating attack",
    "allowed_discovered_attack": "Allowed a discovered attack",
    "allowed_tactic": "Allowed a tactic",
    "positional": "Positional error",
    "missed_mate": "Missed a mate",
    "missed_fork": "Missed a fork",
    "missed_capture": "Missed winning material",
    "missed_check": "Missed a forcing check",
    "missed_discovered_attack": "Missed a discovered attack",
    "missed_discovered_check": "Missed a discovered check",
    "missed_double_check": "Missed a double check",
}


def _user_side(row: dict, names: list[str]) -> str | None:
    lowered = [n.lower() for n in names]
    if row.get("white") and row["white"].lower() in lowered:
        return "white"
    if row.get("black") and row["black"].lower() in lowered:
        return "black"
    return None


def _score(result: str | None, side: str) -> float | None:
    if result == "1-0":
        return 1.0 if side == "white" else 0.0
    if result == "0-1":
        return 0.0 if side == "white" else 1.0
    if result in ("1/2-1/2", "½-½"):
        return 0.5
    return None


def compute_stats(repos: Repositories, player_names: list[str]) -> dict:
    reviews = repos.reviews.all_complete()
    cls = repos.reviews.classifications([r["id"] for r in reviews])
    by_review = defaultdict(list)
    for c in cls:
        by_review[c["review_id"]].append(c)

    identified = bool(player_names)
    trend = []
    acc_values, acpl_values = [], []
    motif_counter: Counter = Counter()
    cat_counter: Counter = Counter()
    openings: dict[str, dict] = {}
    for r in reviews:
        side = _user_side(r, player_names) if identified else None
        sides = [side] if side else ["white", "black"]
        accs = [r[f"{s}_accuracy"] for s in sides if r.get(f"{s}_accuracy") is not None]
        acpls = [r[f"{s}_acpl"] for s in sides if r.get(f"{s}_acpl") is not None]
        acc = round(sum(accs) / len(accs), 1) if accs else None
        acpl = round(sum(acpls) / len(acpls), 1) if acpls else None
        if acc is not None:
            acc_values.append(acc)
        if acpl is not None:
            acpl_values.append(acpl)
        trend.append({"game_id": r["game_id"], "date": r.get("date") or r["created_at"][:10], "accuracy": acc, "acpl": acpl, "label": f"{r.get('white') or '?'} vs {r.get('black') or '?'}"})
        for c in by_review[r["id"]]:
            if c["color"] in sides:
                cat_counter[c["category"]] += 1
                if c["category"] in ("blunder", "mistake", "missed_tactic") and c.get("motif") and c["motif"] != "positional":
                    motif_counter[c["motif"]] += 1
        name = (r.get("opening_name") or "Unknown opening").split(":")[0]
        o = openings.setdefault(name, {"opening": name, "eco": r.get("eco"), "games": 0, "score_sum": 0.0, "scored": 0, "acc_sum": 0.0, "acc_n": 0})
        o["games"] += 1
        if side:
            sc = _score(r.get("result"), side)
            if sc is not None:
                o["score_sum"] += sc
                o["scored"] += 1
        if acc is not None:
            o["acc_sum"] += acc
            o["acc_n"] += 1

    opening_rows = []
    for o in sorted(openings.values(), key=lambda x: -x["games"]):
        opening_rows.append(
            {
                "opening": o["opening"],
                "eco": o["eco"],
                "games": o["games"],
                "score_pct": round(100 * o["score_sum"] / o["scored"], 1) if o["scored"] else None,
                "avg_accuracy": round(o["acc_sum"] / o["acc_n"], 1) if o["acc_n"] else None,
            }
        )

    slope = None
    direction = "insufficient data"
    pts = [(i, t["accuracy"]) for i, t in enumerate(trend) if t["accuracy"] is not None]
    if len(pts) >= 3:
        n = len(pts)
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        den = sum((p[0] - mx) ** 2 for p in pts) or 1
        slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / den
        direction = "improving" if slope > 0.5 else "declining" if slope < -0.5 else "stable"
    for i, t in enumerate(trend):
        window = [x["accuracy"] for x in trend[max(0, i - 4) : i + 1] if x["accuracy"] is not None]
        t["moving_avg"] = round(sum(window) / len(window), 1) if window else None

    sess = repos.sessions.summary()
    return {
        "perspective": "player" if identified else "both_sides",
        "player_names": player_names,
        "games_imported": repos.games.count(),
        "games_analyzed": len(reviews),
        "positions_analyzed": sess["positions"],
        "analysis_sessions": sess["sessions"],
        "engine_evaluations_cached": repos.evals.count(),
        "claude_explanations_cached": repos.explanations.count(),
        "average_accuracy": round(sum(acc_values) / len(acc_values), 1) if acc_values else None,
        "average_acpl": round(sum(acpl_values) / len(acpl_values), 1) if acpl_values else None,
        "category_counts": dict(cat_counter),
        "common_mistakes": [{"motif": m, "label": MOTIF_LABELS.get(m, m.replace("_", " ")), "count": n} for m, n in motif_counter.most_common(8)],
        "openings": opening_rows[:15],
        "trend": trend[-50:],
        "trend_slope": round(slope, 2) if slope is not None else None,
        "trend_direction": direction,
    }
