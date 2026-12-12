"""Classify the on-screen context of a captured board from its window.

The classifier is deliberately conservative (fail-closed): a screen position is
only eligible for engine recommendations when the window positively looks like
an analysis/review page or an offline application. Anything that looks like a
game in progress, or that cannot be identified, is blocked.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

ALLOWED_KINDS = {"analysis", "offline"}

ONLINE_SITES = {
    "chess.com": ("chess.com", "chesscom"),
    "lichess": ("lichess",),
    "chess24": ("chess24",),
    "chesskid": ("chesskid",),
    "playok": ("playok", "kurnik"),
    "chesstempo": ("chesstempo", "chess tempo"),
    "internet chess club": ("internet chess club", "chessclub.com", " icc "),
    "free internet chess server": ("freechess", "fics"),
    "world chess": ("worldchess",),
    "chessable": ("chessable",),
}

BROWSER_PROCESSES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", "vivaldi.exe",
    "arc.exe", "iexplore.exe", "chromium.exe", "librewolf.exe", "waterfox.exe", "safari", "google chrome",
}
ONLINE_APP_PROCESSES = {"chess.com.exe", "chesscom.exe", "lichess.exe"}

# Markers of a game being played. These always win over analysis markers.
STRONG_LIVE_MARKERS = (
    "your turn", "your move", "live chess", "playing", "game in progress", "in progress", "bullet", "blitz",
    "rapid", "daily chess", "daily game", "tournament", "arena", "swiss", "correspondence", "play chess",
    "play online", "play vs", "play against", "puzzle rush", "puzzle battle", "puzzle storm", "puzzle streak",
    "match", "challenge", "waiting for opponent", "seeking", "lobby", "rated", "casual game", "ongoing",
)
_CLOCK_RE = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)")
WEAK_LIVE_MARKERS = (" vs ", " vs. ", " - vs - ", " versus ")
ANALYSIS_MARKERS = (
    "analysis", "analyse", "analyze", "game review", "board editor", "editor", "opening explorer", "explorer",
    "study", "studies", "pgn viewer", "game archive", "archive",
)
OFFLINE_APPS = (
    "chessbase", "scid", "arena chess", "lucas chess", "banksia", "cute chess", "en croissant", "chessx",
    "hiarcs", "fritz", "shredder gui", "photos", "paint", "imageglass", "image viewer", "irfanview",
    "snipping tool", "chessvision ai sample", "preview",
)
LOCAL_FILE_RE = re.compile(r"\.(png|jpe?g|bmp|gif|webp|pgn|fen)\b|file:///", re.IGNORECASE)


@dataclass
class WindowContext:
    title: str
    process_name: str | None = None
    pid: int | None = None


@dataclass
class ContextVerdict:
    kind: str  # 'analysis' | 'offline' | 'active_game' | 'unknown'
    reason_code: str
    message: str
    site: str | None = None
    title: str | None = None
    matched: str | None = None

    @property
    def allowed(self) -> bool:
        return self.kind in ALLOWED_KINDS

    def to_dict(self) -> dict:
        d = asdict(self)
        d["allowed"] = self.allowed
        return d


def _word_in(needle: str, text: str) -> bool:
    return bool(needle) and re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", text) is not None


def _find_site(text: str) -> str | None:
    for site, needles in ONLINE_SITES.items():
        if any(n in text for n in needles):
            return site
    return None


def classify_window(ctx: WindowContext | None, extra_blocked: list[str] | None = None) -> ContextVerdict:
    if ctx is None or not (ctx.title or "").strip():
        return ContextVerdict(
            "unknown",
            "context_unavailable",
            "The window behind the selected region could not be identified, so engine recommendations stay off.",
        )
    title = ctx.title.strip()
    text = f" {title.lower()} "
    proc = (ctx.process_name or "").lower()
    site = _find_site(text) or ("chess.com" if proc in ONLINE_APP_PROCESSES else None)
    is_browser = proc in BROWSER_PROCESSES

    online_context = bool(site) or proc in ONLINE_APP_PROCESSES or (is_browser and "chess" in text)
    # When the process is unknown, a chess title is treated as possibly online (fail-closed).
    if not proc and "chess" in text:
        online_context = True
    user_markers = [k for k in (extra_blocked or []) if k.strip()]
    for kw in [*user_markers, *STRONG_LIVE_MARKERS]:
        k = kw.lower().strip()
        if _word_in(k, text) and (online_context or kw in user_markers):
            return ContextVerdict(
                "active_game",
                "live_game_marker",
                "This looks like an online game in progress. Engine recommendations are disabled.",
                site,
                title,
                kw,
            )
    if online_context and _CLOCK_RE.search(title):
        return ContextVerdict(
            "active_game", "clock_in_title", "A running game clock appears in the window title.", site, title, "clock"
        )

    analysis_hit = next((m for m in ANALYSIS_MARKERS if m in text), None)
    weak_hit = next((m for m in WEAK_LIVE_MARKERS if m in text), None)

    if site or proc in ONLINE_APP_PROCESSES:
        if weak_hit and not analysis_hit:
            return ContextVerdict(
                "active_game",
                "player_vs_player",
                "The window shows a player-versus-player game page; it may be live.",
                site,
                title,
                weak_hit.strip(),
            )
        if analysis_hit:
            return ContextVerdict(
                "analysis", "analysis_page", f"Recognised as a {site} analysis/review page.", site, title, analysis_hit
            )
        return ContextVerdict(
            "unknown",
            "unrecognised_online_page",
            f"This {site} page is not a recognised analysis or review page, so recommendations stay off.",
            site,
            title,
        )

    if LOCAL_FILE_RE.search(title):
        return ContextVerdict("offline", "local_file", "Recognised as a local file.", None, title)
    offline = next((a for a in OFFLINE_APPS if a in text), None)
    if offline and not is_browser:
        return ContextVerdict("offline", "offline_application", f"Recognised offline application ({offline}).", None, title, offline)
    if is_browser and "chess" in text:
        return ContextVerdict(
            "unknown", "unrecognised_chess_site", "Unrecognised chess website; recommendations stay off.", None, title
        )
    return ContextVerdict(
        "unknown",
        "unrecognised_window",
        "The window is not a recognised analysis page or offline chess application.",
        None,
        title,
    )


def is_live_game_window(ctx: WindowContext, extra_blocked: list[str] | None = None) -> ContextVerdict | None:
    """Used by the guardian: returns a verdict only when a window is clearly a live game."""
    v = classify_window(ctx, extra_blocked)
    if v.kind == "active_game":
        return v
    return None
