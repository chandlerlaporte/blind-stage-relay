# ChessVision AI

A Windows desktop study tool for chess. It reads a chessboard from a region of your screen, from a screenshot, from PGN or from a FEN you enter, then:

- analyzes the position with a local **Stockfish 18** (top three moves, evaluation, principal variations, mate detection, threats);
- breaks the position down: material, king safety, piece activity, pawn structure, center and space;
- names the opening from the Lichess opening database;
- explains the engine's ideas in plain language with **Claude**, grounded in the engine output;
- reviews finished games for free, offline: Great/Best/Excellent/Good/Book/Inaccuracy/Mistake/Blunder grades, accuracy per player, eval graph, and a coach comment on every move that explains what the engine's reply wins and what was better;
- pulls your latest finished games from Chess.com or Lichess by username (public APIs, no login) and reviews them in one click;
- tracks your statistics over time.

Everything runs in a compact, always-on-top overlay (430×680) with a separate settings window.

> **Fair play.** ChessVision AI never gives move suggestions during a live online game, rated or casual. If it cannot tell whether a game is live, it assumes it is (fail-closed). It never moves pieces, clicks the board, injects scripts into websites, scrapes pages, or stores site passwords or cookies; the only site data it reads is your finished games from the public Chess.com/Lichess APIs, when you ask. See [docs/SAFETY.md](docs/SAFETY.md).

## Install (Windows 10/11, x64)

1. Run `ChessVision-AI-Setup-1.0.0.exe`. It installs per user and needs no administrator rights. Python, the backend and Stockfish are bundled.
2. Start **ChessVision AI** and follow the setup wizard: the fair-play policy, engine check, optional Claude key, analysis preset, appearance, a recognition test and a sample analysis.
3. Optional: get an API key at https://console.anthropic.com/ and enter it in the wizard or in Settings → Claude. The key is encrypted with your Windows account and never reaches the window's code. Without a key the app runs in demo mode: engine analysis works fully, and explanations are offline summaries built from the engine output.

Show or hide the overlay with **Ctrl+Shift+Space** (configurable). Switch tabs with **Alt+1…5**. In game review, step through moves with **← → Home End** and jump between key moments with **↓ ↑**.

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

From Linux or macOS without Wine, `npm run dist:win:cross` builds the same app and packages it with `makensis` and `installer-cross/chessvision.nsi`. `.github/workflows/windows.yml` runs the whole pipeline on a Windows runner (tests, isolated-runtime smoke test, Electron e2e, installer). Publishing a GitHub release runs the same pipeline and attaches the installer and its SHA-256 checksum to the release.

The installer is not code-signed. Windows SmartScreen will warn until you sign it with your own certificate (set `CSC_LINK`/`CSC_KEY_PASSWORD` for electron-builder).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): processes, modules, data flow, API, database
- [docs/SAFETY.md](docs/SAFETY.md): the fair-play gate and how it fails closed
- [docs/VISION.md](docs/VISION.md): board detection and piece recognition
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): configuration, testing, packaging, phase log

## Licenses

ChessVision AI's source is MIT-licensed ([LICENSE](LICENSE)). The installer bundles Stockfish (GPL v3, run as a separate process), python-chess (GPL v3) and other components; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Opening data: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0).

---

<!-- The section below is the Blind Stage relay README from main, kept unchanged. -->

# Blind Stage co-op relay: deploy guide

This folder is a complete, dependency-free Node server that pairs a driver and a navigator for online co-op. It's 4 files: `index.js`, `relay.js`, `package.json`, `render.yaml`. It holds no player data and no accounts; it only forwards small messages between two players in a room.

**Recommended host: [Render](https://render.com) free plan.** Free web services stay awake while players are connected, and sleep after 15 minutes with no traffic. Waking takes up to a minute; the game shows "Waking up the co-op server…" and keeps retrying, and also starts waking the server as soon as a player opens a co-op tab. 750 free hours a month is enough for one service running all month.

---

## Deploy in about 10 minutes (no command line needed)

**1. Put the server files on GitHub**
1. Create a free account at github.com (skip if you have one).
2. Click **New repository**, name it `blind-stage-relay`; **Private** is fine. Click **Create repository**.
3. On the empty repo page click **uploading an existing file**, then drag in the 4 files from this folder:
   `index.js`, `relay.js`, `package.json`, `render.yaml`. Click **Commit changes**.

**2. Create the service on Render**
1. Sign up at render.com with **Sign in with GitHub** (that also gives Render access to the repo).
2. Click **New → Blueprint**, pick the `blind-stage-relay` repo, then **Apply**. Render reads `render.yaml` and creates a free web service named `blind-stage-relay`.
   - Or **New → Web Service** with these settings: Runtime **Node**, Build command `echo "no build step"`, Start command `node index.js`, Instance type **Free**, Health check path `/health`.
3. Wait for the deploy to show **Live** (a minute or two).

**3. Check it**
Open `https://blind-stage-relay.onrender.com/health` (use the URL Render shows if it's different). You should see:
```json
{"ok":true,"service":"blind-stage-relay","rooms":0,"players":0}
```

**4. Point the game at it**
Rebuild the itch.io zip with the relay address (`wss://`, ending in `/ws`):
```
node build.js --relay=wss://blind-stage-relay.onrender.com/ws
```
Then upload the new `dist/blind-stage-web-demo.zip` to itch.io, replacing the old one. Co-op then works between any two players online.

---

## Settings
- `ALLOWED_ORIGINS` (optional env var in Render → Environment): comma-separated regexes for the web pages allowed to connect. The default allows itch.io embeds, localhost and home networks. Add your own domain if you host the game elsewhere, e.g. `^https://([a-z0-9-]+\.)*itch\.(zone|io)$,^https://blindstage\.com$`. Set `*` to allow any page.
- `PORT`: set automatically by Render.

## Built-in protections
- Only pages from allowed sites can connect (others get `403`).
- Flood guard: a client sending more than 60 messages a second (sustained) is disconnected. The game sends 20.
- Messages are capped at 16 KB; at most 2000 connected players; dead connections are dropped after 70 s without a heartbeat.
- Room codes are 4 letters; a room holds exactly one driver and one navigator.

## Costs and limits
- Free plan: $0, sleeps after 15 idle minutes, can be restarted by Render at any time. Players in a stage at that moment get disconnected and can reconnect with a new code.
- If co-op gets popular, switch the service to a paid instance type in Render (a few dollars a month) so it never sleeps. No code changes needed.

## Local testing
`node index.js` runs it on port 8080 (or the launch config `blind-stage-relay`). Build a test zip with `node build.js --relay=ws://localhost:8080/ws` and serve it with the `blind-stage-demo-build` launch config.
