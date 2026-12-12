# ChessVision AI

A Windows desktop study tool for chess. It reads a chessboard from a region of your screen, from a screenshot, from PGN or from a FEN you enter, then:

- analyzes the position with a local **Stockfish 18** (top three moves, evaluation, principal variations, mate detection, threats);
- breaks the position down: material, king safety, piece activity, pawn structure, center and space;
- names the opening from the Lichess opening database;
- explains the engine's ideas in plain language with **Claude**, grounded in the engine output;
- reviews finished games: move grades, eval graph, turning points and a coach's summary;
- tracks your statistics over time.

Everything runs in a compact, always-on-top overlay (430×680) with a separate settings window.

> **Fair play.** ChessVision AI never gives move suggestions during a live online game, rated or casual. If it cannot tell whether a game is live, it assumes it is (fail-closed). It never moves pieces, clicks the board, injects scripts into websites, reads site data, or stores site passwords or cookies. See [docs/SAFETY.md](docs/SAFETY.md).

## Install (Windows 10/11, x64)

1. Run `ChessVision-AI-Setup-1.0.0.exe`. It installs per user and needs no administrator rights. Python, the backend and Stockfish are bundled.
2. Start **ChessVision AI** and follow the setup wizard: the fair-play policy, engine check, optional Claude key, analysis preset, appearance, a recognition test and a sample analysis.
3. Optional: get an API key at https://console.anthropic.com/ and enter it in the wizard or in Settings → Claude. The key is encrypted with your Windows account and never reaches the window's code. Without a key the app runs in demo mode: engine analysis works fully, and explanations are offline summaries built from the engine output.

Show or hide the overlay with **Ctrl+Shift+Space** (configurable). Switch tabs with **Alt+1…5**. In game review, step through moves with **← → Home End**.

## Using it

| Source | Engine suggestions |
|---|---|
| Analysis board, finished-game review page, offline app (recognized window) | ✅ |
| Screenshot you upload, PGN, position you enter | ✅ (blocked during the 2-minute lockout after a live game is seen) |
| Live online game, or a window that cannot be identified | ❌ Recognition still works; suggestions are hidden |

- **Region / Capture / Watch.** Drag a box around the board once. *Capture* reads it once. *Watch* follows the board, waits for it to settle and re-analyzes after each move.
- **Low-confidence reads** open the editor with uncertain squares outlined in gold. Fix them and confirm. Uploaded images are always confirmed.
- **Calibration** (Settings → Capture) teaches the app your piece set: show the starting position, select the region and click *Calibrate*.

## Build from source

Requirements: Python 3.12+ (3.13 tested), Node 22, and Git. On Windows use PowerShell; adjust paths for other systems.

```bash
python -m venv .venv
```
```bash
.venv/bin/pip install -r backend/requirements-dev.txt     # Windows: .venv\Scripts\pip
```
```bash
python scripts/fetch_stockfish.py                       # downloads the official Stockfish 18 binary
```
```bash
cd desktop && npm ci && npm run dev                      # Vite + Electron + backend, with hot reload
```

### Tests

```bash
python -m pytest -q                                      # backend, engine, vision, safety (uses Stockfish)
```
```bash
cd desktop && npm test                                   # renderer unit and component tests
```
```bash
cd desktop && npm run build && npm run test:e2e          # Electron end-to-end (use xvfb-run on Linux)
```
```bash
python scripts/smoke_backend.py                          # backend started the way the app starts it
```

### Windows installer

On Windows:

```bash
python scripts/build_windows_runtime.py                  # bundled CPython 3.13 + wheels + Stockfish -> resources/python-win
```
```bash
cd desktop && npm run dist:win                           # electron-builder NSIS -> desktop/release/
```

From Linux or macOS without Wine, `npm run dist:win:cross` builds the same app and packages it with `makensis` and `build/installer.nsi`. `.github/workflows/windows.yml` runs the whole pipeline on a Windows runner (tests, isolated-runtime smoke test, Electron e2e, installer).

The installer is not code-signed. Windows SmartScreen will warn until you sign it with your own certificate (set `CSC_LINK`/`CSC_KEY_PASSWORD` for electron-builder).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): processes, modules, data flow, API, database
- [docs/SAFETY.md](docs/SAFETY.md): the fair-play gate and how it fails closed
- [docs/VISION.md](docs/VISION.md): board detection and piece recognition
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): configuration, testing, packaging, phase log

## Licenses

ChessVision AI's source is MIT-licensed ([LICENSE](LICENSE)). The installer bundles Stockfish (GPL v3, run as a separate process), python-chess (GPL v3) and other components; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Opening data: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0).
