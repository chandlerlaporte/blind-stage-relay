# Architecture

```
┌──────────────── Electron (desktop/) ────────────────┐         ┌──────────── Python backend (backend/chessvision) ────────────┐
│ main process                                        │ spawn   │ server.py: uvicorn on 127.0.0.1:<random port>                │
│  • windows: overlay 430×680, settings, region picker│───────► │ api/: FastAPI routers, token auth, WebSocket events          │
│  • app:// protocol with CSP, permission lock-down   │ stdin   │ safety/: fail-closed gate, window classifier, guardian       │
│  • safeStorage (DPAPI) for the Claude key           │ pipe    │ vision/: capture, board detection, recognition, change det.  │
│  • zod-validated IPC, global show/hide shortcut     │         │ watcher/: live watch loop (capture→recognize→gate→analyze)   │
│ preload (sandboxed): window.chessvision bridge      │         │ engine/: Stockfish UCI manager (separate process)  ──────────┼──► stockfish.exe
│ renderer (React + Tailwind): tabs, charts, wizard   │ HTTP+WS │ chesscore/: python-chess validation, SAN, features, tactics  │
│  ──────────────────────────────────────────────────►│ token   │ analysis/: analysis service, game review, stats              │
└─────────────────────────────────────────────────────┘         │ ai/: Claude analyst (structured JSON), offline explainer     │──► Claude API
                                                                │ openings/: Lichess opening book                              │
                                                                │ database/: SQLite (WAL), repositories, backups               │
                                                                └───────────────────────────────────────────────────────────────┘
```

## Processes and trust boundaries

- **Main process** owns the windows, secure storage and the backend's lifecycle. It generates two random tokens per launch: an API token for the renderer and an admin token used only by main for `/api/internal/*` (pushing a new Claude key, shutdown).
- **Renderer** runs with `contextIsolation`, `sandbox` and no Node integration. Its CSP forbids inline and remote scripts. It reaches the OS only through the narrow `window.chessvision` bridge, whose IPC handlers check the sender and validate every payload with zod. Navigation and `window.open` are blocked, and all permission requests are denied.
- **Backend** binds 127.0.0.1 only, accepts `Host: 127.0.0.1|localhost`, requires the token on every route except `/api/health`, and exits when its stdin pipe closes, so it never outlives the app.
- **Stockfish** is its own process, driven over UCI by `engine/manager.py`. A watchdog restarts it after a crash, and analyses are serialized.
- **Claude** is called only by the backend, with the key from DPAPI storage, passed by the main process through the environment or the admin endpoint. The key never enters renderer memory.

## Analysis flow

1. A position arrives with a `source`: `manual`, `pgn`, `image`, `screen`, `offline`, `demo` or `review`.
2. `SafetyGate.evaluate()` decides first (see SAFETY.md). A refusal returns `403 {"error":"blocked"}`; the UI hides all suggestions and shows the reason.
3. `AnalysisService` validates the FEN with python-chess, then checks the memory LRU and the `engine_evaluations` table. Identical concurrent requests are coalesced into one.
4. Stockfish runs with the preset's depth and time limits and Multi-PV 3, streaming progress over the WebSocket. An optional short threat probe asks what the opponent would do if it were their move.
5. Engine moves are re-validated as legal and converted to SAN. Results include eval in centipawns or mate from both points of view, win percentages, PVs, a feature breakdown, tactical motifs along each line, and the opening.
6. **Explain**: the analyst sends the engine facts, as JSON, to Claude (`claude-opus-5-5` via `beta.messages.create`, JSON-schema structured output, server-side fallback enabled). The answer is checked: every SAN move must be legal and appear in an engine line, and claimed evaluations must match. One correction retry is made. Mismatches are marked `unverified`. Results are cached by (position, analysis hash, model). If Claude is unavailable, the offline explainer builds the same A–G structure from engine facts only.

## Live watch

`watcher/live.py` loops at `capture_interval_ms`: grab the region, crop to the last board location, and run the per-cell change detector. Once the board has been stable for `capture_stable_frames` frames it is read, and the move is inferred from the previous position. The window is classified and passed to the gate; a debounced analysis follows if allowed. Every step publishes events (`watch.position`, `analysis.result`, `analysis.blocked`, …). Recognition events keep flowing while suggestions are blocked.

## Game review

PGN import deduplicates games by hash. Review runs as a background job: every position is evaluated, then each move is graded with a win-percentage model. Grades are assigned only when the evaluation change supports them; when the played move is one of the engine's candidates, its loss is taken from that same search. Thresholds, as win-% loss for the mover: ≥ 30 or allowing a forced mate: blunder, ≥ 20 mistake, ≥ 10 inaccuracy. *Best* is the engine's top move and *Excellent* a different move losing < 2 %. *Strong* (shown as *Great*) means the engine's only good move: the second-best is ≥ 15 % worse, and the position had more than two legal moves and was not a simple recapture. *Brilliant* means the top move sacrifices ≥ 2 points along the engine line while keeping ≥ 50 %, in an undecided position. *Missed tactic* means that at an inaccuracy or worse, the engine's best move started a forcing line (mate, or a check/capture line winning ≥ 2 points) worth ≥ 15 %. Unfinished online games (`Result *` from a site) are refused.

Game accuracy follows the Lichess method (volatility-weighted mean of per-move accuracy, averaged with the harmonic mean). Each move also gets a coach comment (`analysis/commentary.py`) built only from engine lines and board facts: what the refutation wins (lines are cut where material has settled, never mid-capture or on a check), forks, pieces left loose, mates, the better move with its evaluation, pawn-structure and king-safety changes, and the book opening name. Nothing in a comment comes from a language model; Claude can still be asked for a summary on top. Reviews store a version number and older ones are rebuilt.

`online/fetch.py` downloads finished games for a username from the Chess.com PubAPI (latest three monthly archives) or the Lichess export API; see [SAFETY.md](SAFETY.md) for what is and is not sent.

## REST API (all under `/api`, token required unless noted)

| Area | Endpoints |
|---|---|
| System | `GET health` (public), `GET status`, `GET/PATCH settings`, `GET engine`, `POST engine/restart`, `GET safety`, `GET safety/events`, `GET ai`, `POST ai/test`, `POST system/backup` |
| Position | `POST position/validate`, `POST position/move`, `POST analysis`, `POST analysis/explain`, `POST openings/identify` |
| Vision | `GET vision/monitors`, `POST vision/capture`, `POST vision/recognize-image`, `POST vision/calibrate`, `GET vision/profiles`, `POST vision/profiles/{id}/activate`, `POST vision/profiles/deactivate`, `DELETE vision/profiles/{id}`, `POST vision/watch/start`, `POST vision/watch/stop`, `GET vision/watch`, `GET vision/sample-board` |
| Games | `POST games/import`, `POST games/import/online`, `GET games`, `GET/DELETE games/{id}`, `POST games/{id}/review`, `GET reviews/jobs/{id}`, `POST reviews/jobs/{id}/cancel`, `GET games/{id}/review`, `POST games/{id}/review/explain`, `GET stats`, `GET samples/pgn` |
| Events | `WS ws?token=…` |
| Internal (admin token) | `POST internal/credentials`, `POST internal/shutdown` |

Request bodies are strict pydantic models (unknown fields rejected, sizes bounded).

## Database (`%APPDATA%\ChessVision AI\chessvision.sqlite3`)

Tables: `schema_meta`, `user_settings`, `positions`, `games`, `moves`, `engine_evaluations`, `claude_explanations`, `analysis_sessions`, `session_positions`, `game_reviews`, `move_classifications`, `openings`, `vision_profiles`, `safety_events`.

Positions are keyed by EPD and games by PGN hash, so duplicates are not stored twice. Engine results are keyed by (EPD, engine, depth, time, multipv), and explanations by (EPD, analysis hash, model, kind). The database runs in WAL mode. It is backed up at start-up when the last backup is older than 24 h and every 6 h while running; the last 7 backups are kept.

## Frontend layout (`desktop/`)

- `electron/`: `main.ts`, `windows.ts`, `backend.ts`, `credentials.ts`, `store.ts`, `ipc-schemas.ts`, `preload.ts`
- `frontend/services/`: typed API client, WebSocket event stream, bridge
- `frontend/hooks/useApp.tsx`: app state, and hides recommendations whenever the gate refuses or a live game is seen
- `frontend/components/`: board (SVG), eval bar, candidates, explanation, position editor, eval graph, charts, safety banner
- `frontend/pages/`: overlay (Live, Breakdown, Compare, Review, Stats), Settings, RegionSelector, SetupWizard
