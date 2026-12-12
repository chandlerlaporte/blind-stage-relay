# Development

## Layout

```
backend/            Python package `chessvision` (FastAPI backend) + requirements
desktop/            Electron main/preload (electron/), React renderer (frontend/), tests/, tests-e2e/, build/
resources/          samples (PGN, positions), fonts, stockfish/ (license + downloaded binaries), python-win/ (built)
scripts/            fetch_stockfish.py, build_windows_runtime.py, smoke_backend.py, build_openings.py
tests/              pytest suites: backend/, engine/, safety/, vision/, fixtures/
```

## Configuration

User settings live in SQLite and are edited in the Settings window. Environment variables, mostly for development, are listed in `.env.example`. The backend reads `CHESSVISION_*` variables (data dir, resources dir, port, tokens, log level), `STOCKFISH_PATH`, `CHESSVISION_CLAUDE_MODEL` and `ANTHROPIC_API_KEY`.

Logs go to `%APPDATA%\ChessVision AI\logs\` (backend log with rotation, plus `backend-stdio.log` from the main process).

## Running pieces separately

```bash
cd backend && CHESSVISION_PORT=8765 CHESSVISION_API_TOKEN=dev-token ../.venv/bin/python -m chessvision.server
```
```bash
cd desktop && CHESSVISION_BACKEND_URL=http://127.0.0.1:8765 CHESSVISION_API_TOKEN=dev-token npm run dev
```

The renderer also runs in a normal browser (`npx vite`) against such a backend. The bridge then falls back to browser stubs, so secure key storage and region selection are not available there.

## Claude integration

`backend/chessvision/ai/analyst.py` uses the official `anthropic` SDK:

- `beta.messages.create` with `output_config.format` set to a JSON schema, and `effort` from settings (default `medium`);
- the `server-side-fallback-2026-07-01` beta with `fallbacks: "default"`, so a refused request is retried on a fallback model;
- no `temperature` or `thinking` parameters, as the model requires.

The prompt passes only engine facts and asks for explanation, not new analysis. Responses are validated against the engine lines (see ARCHITECTURE.md). Failures are reported as typed reasons (`auth`, `rate_limited`, `overloaded`, `network`, `refusal`, `truncated`, `invalid_output`); the app then falls back to the offline explainer.

## Phase log

| Phase | Scope | Verified by |
|---|---|---|
| 1–2 | Config, logging, SQLite schema and repositories, python-chess core (validation, SAN, features, tactics), Stockfish manager | `tests/backend/test_chesscore.py`, `test_database.py`, `tests/engine/*` against real Stockfish 18 |
| 3 | Screen capture, board detection, recognition, calibration, change detection | `tests/vision/test_recognition.py` (synthetic boards, flipped, themes, invalid boards) |
| 4–5 | FastAPI API and WebSocket, Claude analyst + offline explainer, Electron shell, React overlay | `tests/backend/test_api.py`, `test_claude_analyst.py` (fake client: request shape, retries, failures), `desktop/tests/*` |
| 6–8 | PGN import and review, classification, stats, openings, safety gate, guardian, live watcher | `test_pgn_openings.py`, `test_classification_stats.py`, `tests/safety/*` incl. end-to-end watcher |
| 9 | Setup wizard, settings, packaging, docs | `desktop/tests-e2e/run.mjs` (Electron + backend + Stockfish under xvfb), `scripts/smoke_backend.py`, installer build |
| 10 | Coach-style game review (per-move comments, Great/Excellent grades, Lichess-style accuracy), finished-game import from Chess.com/Lichess public APIs, auto-review | `test_review_coach.py` (mocked HTTP: no credentials sent, unfinished and variant games dropped), `desktop/tests/review-coach.test.tsx` |

Numbers from the last full run are in the project summary. Parts that need Windows have not run in the Linux development container and are covered by `.github/workflows/windows.yml`: the Win32 window probe and guardian, DPAPI key storage, the NSIS installer running, and the bundled-runtime smoke test.
