"""Download a player's finished games from the public Chess.com and Lichess APIs.

Only documented, unauthenticated endpoints are used:

* Chess.com Published-Data API: ``/pub/player/{user}/games/archives`` and the
  monthly archive it lists. Archives contain completed games only.
* Lichess API: ``/api/games/user/{user}`` with ``ongoing=false``.

No login, cookie or password is ever involved, requests are made one at a
time, and every game is checked again here: a game without a final result
("1-0", "0-1" or "1/2-1/2") is dropped, so a game in progress can never be
imported.
"""

from __future__ import annotations

import re

import httpx

CHESSCOM_API = "https://api.chess.com"
LICHESS_API = "https://lichess.org"
USER_AGENT = "ChessVision-AI/1.0 (desktop app; post-game review of finished games)"
FINISHED_RESULTS = ("1-0", "0-1", "1/2-1/2")
_USERNAME = re.compile(r"^[A-Za-z0-9_-]{2,30}$")
_RESULT_TAG = re.compile(r'^\[Result "([^"]*)"\]', re.MULTILINE)
MAX_ARCHIVES = 3
TIMEOUT = httpx.Timeout(20.0, connect=10.0)


class OnlineImportError(Exception):
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def valid_username(name: str) -> bool:
    return bool(_USERNAME.match(name or ""))


def _finished(pgn: str) -> bool:
    m = _RESULT_TAG.search(pgn)
    return bool(m and m.group(1) in FINISHED_RESULTS)


def _check(resp: httpx.Response, site: str, username: str) -> None:
    if resp.status_code == 404:
        raise OnlineImportError("user_not_found", f"No {site} player named '{username}' was found.", 404)
    if resp.status_code == 429:
        raise OnlineImportError("rate_limited", f"{site} is limiting requests right now. Try again in a minute.", 429)
    if resp.status_code >= 400:
        raise OnlineImportError("site_error", f"{site} answered with HTTP {resp.status_code}.", 502)


async def _chesscom(client: httpx.AsyncClient, username: str, max_games: int) -> list[str]:
    user = username.lower()
    resp = await client.get(f"{CHESSCOM_API}/pub/player/{user}/games/archives")
    _check(resp, "Chess.com", username)
    archives = [a for a in (resp.json().get("archives") or []) if isinstance(a, str) and a.startswith(f"{CHESSCOM_API}/pub/player/")]
    games: list[dict] = []
    for url in reversed(archives[-MAX_ARCHIVES:]):
        r = await client.get(url)
        _check(r, "Chess.com", username)
        for g in r.json().get("games") or []:
            if g.get("rules", "chess") != "chess" or not isinstance(g.get("pgn"), str):
                continue
            games.append(g)
        if len(games) >= max_games:
            break
    games.sort(key=lambda g: g.get("end_time") or 0, reverse=True)
    return [g["pgn"] for g in games if _finished(g["pgn"])][:max_games]


async def _lichess(client: httpx.AsyncClient, username: str, max_games: int) -> list[str]:
    resp = await client.get(
        f"{LICHESS_API}/api/games/user/{username}",
        params={"max": max_games, "ongoing": "false", "finished": "true", "moves": "true", "clocks": "false", "evals": "false", "opening": "false"},
        headers={"Accept": "application/x-chess-pgn"},
    )
    _check(resp, "Lichess", username)
    text = resp.text.strip()
    if not text:
        return []
    chunks = re.split(r"\n\s*\n(?=\[Event )", text)
    return [c.strip() + "\n" for c in chunks if c.strip() and _finished(c)][:max_games]


async def fetch_finished_games(site: str, username: str, max_games: int = 10, transport: httpx.AsyncBaseTransport | None = None) -> list[str]:
    """Return up to ``max_games`` finished games as PGN strings, newest first."""
    if site not in ("chesscom", "lichess"):
        raise OnlineImportError("bad_site", "Unknown site.", 422)
    if not valid_username(username):
        raise OnlineImportError("bad_username", "Usernames are 2-30 letters, digits, '_' or '-'.", 422)
    max_games = max(1, min(50, int(max_games)))
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, transport=transport, follow_redirects=False) as client:
            if site == "chesscom":
                return await _chesscom(client, username, max_games)
            return await _lichess(client, username, max_games)
    except OnlineImportError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise OnlineImportError("network", f"Could not reach {'Chess.com' if site == 'chesscom' else 'Lichess'}: {exc.__class__.__name__}.", 502) from exc
