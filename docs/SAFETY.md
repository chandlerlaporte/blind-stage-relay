# Fair-play safety

ChessVision AI is a study tool. It must never help during a live online game, rated or casual, and it must not interfere with chess sites.

## What the app never does

- It does not play or suggest moves into a live game, click board squares, or simulate input.
- It does not inject scripts, read page contents, call private endpoints, or open browser developer tools.
- It does not store site passwords, cookies or sessions. From the screen it reads only the pixels of the region you select.
- The one site data it reads is your **finished** games, from the public, documented Chess.com PubAPI (`api.chess.com/pub/player/{user}/games/…`) and Lichess export API (`lichess.org/api/games/user/{user}?finished=true`), only for the username you enter, and only when you click *Review my latest game* / *Get recent games* or turn on the optional 5-minute check. No login, cookie or token is sent. Games without a final result (`1-0`, `0-1`, `1/2-1/2`) and variants are dropped, and the review itself still passes the gate, so it waits out any live-game lockout before it starts.

## The gate (`backend/chessvision/safety/gate.py`)

Every analysis request passes `SafetyGate.evaluate(source, fen)` before Stockfish is consulted. Recommendations need a positive reason to be allowed:

| Source | Allowed when |
|---|---|
| `screen` | the exact board placement was captured from a window classified as an analysis page, a finished-game review, or an offline app, and that clearance is recent |
| `manual`, `pgn`, `image`, `offline`, `demo`, `review` | no live-game lockout is active and the position is not one recently read from a blocked screen |

Fail-closed rules:

1. **Unknown screen context = blocked.** If the window under the region cannot be identified (no title, unrecognized site, probe error), the result is `screen_context_unverified`.
2. **Live game seen = global lockout.** When a live game is detected, by a capture, the live watcher or the background guardian, every source is blocked (manual entry and PGN included) until no live game has been seen for 120 s.
3. **Blocked positions are remembered.** Placements read from a blocked screen are refused for 30 minutes even if they are typed in by hand or uploaded as an image.
4. **Errors block.** Any exception while classifying produces a refusal, never an allowance.
5. **Game review** refuses PGNs that look like an unfinished online game (`Result "*"` with an online `Site`).

## Window classification (`safety/context.py`)

The window under the selected region is classified from its title and process name:

- **Live (blocked)**: clocks (`5:00`), "vs" titles, "your turn", "playing", "live chess", "play online", "rated", "casual game", "bullet", "blitz", "rapid", "daily", "tournament", "arena", "swiss", "match", "challenge", "lobby", timed puzzle modes (rush, battle, storm, streak), and your own extra keywords from Settings.
- **Analysis (allowed)**: "analysis", "analyze", "game review", "board editor", "opening explorer", "study", "PGN viewer", "game archive".
- **Offline (allowed)**: desktop chess GUIs (ChessBase, Scid, Lucas Chess, En Croissant, Arena, Banksia…), image viewers, and local files (`.png`, `.pgn`, `file:///`).
- **Unknown (blocked)**: everything else.

Live markers always win over analysis markers in the same title.

## Guardian (`safety/guardian.py`, Windows)

Every 2 s the guardian enumerates top-level windows. Any window classified as a live game triggers the lockout, even when no capture is running. On other platforms the guardian is unavailable and screen sources stay fail-closed.

## In the UI

- A red banner explains the lockout; a yellow one explains an unverified context. The board is still shown, because recognition keeps working, but the best move, candidates, arrows, eval bar, breakdown, comparison and explanations are all hidden.
- The setup wizard requires you to accept the policy.
- Settings → Fair play shows the guardian status, the lockout timer and recent decisions (also stored in the `safety_events` table).
- By default the overlay is excluded from screen capture and screen sharing (`setContentProtection`).

## Tests

`tests/safety/*` (classifier, gate, guardian, live watcher with synthetic frames), `tests/backend/test_api.py` (lockout across sources, unfinished-game refusal), `desktop/tests/live-safety.test.tsx` (UI hides everything) and `desktop/tests-e2e/run.mjs`. The last one draws a real board on screen in an unidentified window, captures it, and asserts the board is read correctly while no suggestion appears.

## Limits

Window titles can be ambiguous, and some sites use the same page for play and analysis. The classifier therefore errs towards blocking. If a legitimate analysis page is blocked, enter the position with the FEN editor or upload a screenshot, unless a live-game lockout is active. Detection depends on what windows reveal, so it is a safeguard, not a guarantee. You are responsible for following your site's fair-play rules.
