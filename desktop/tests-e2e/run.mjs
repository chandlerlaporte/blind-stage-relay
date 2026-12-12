/**
 * End-to-end test of the packaged-style Electron app (main + preload + renderer + Python backend).
 * Run under a display (xvfb-run on Linux CI): `npm run build && npm run test:e2e`.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { _electron: electron } = require("playwright");

const here = path.dirname(fileURLToPath(import.meta.url));
const appDir = path.resolve(here, "..");
const userData = fs.mkdtempSync(path.join(os.tmpdir(), "chessvision-e2e-"));
const shots = process.env.E2E_SCREENSHOTS || path.join(userData, "shots");
fs.mkdirSync(shots, { recursive: true });

const results = [];
async function step(name, fn) {
  const t0 = Date.now();
  try {
    await fn();
    results.push({ name, ok: true, ms: Date.now() - t0 });
    console.log(`  ✓ ${name} (${Date.now() - t0} ms)`);
  } catch (err) {
    results.push({ name, ok: false, err });
    console.log(`  ✗ ${name}\n    ${String(err?.stack || err).split("\n").slice(0, 6).join("\n    ")}`);
  }
}

function launch() {
  const env = { ...process.env, CHESSVISION_USER_DATA: userData, CHESSVISION_NO_SANDBOX: process.platform === "linux" ? "1" : "", NODE_ENV: "test" };
  delete env.ANTHROPIC_API_KEY;
  delete env.VITE_DEV_SERVER_URL;
  delete env.CHESSVISION_BACKEND_URL;
  return electron.launch({ executablePath: require("electron"), args: [appDir], cwd: appDir, env, timeout: 60_000 });
}

/** The overlay is the window whose URL has no #/settings or #/region route. */
async function overlayOf(app) {
  const win = await app.firstWindow();
  await win.waitForLoadState("domcontentloaded");
  return win;
}

const bw = (app, fn, arg) => app.evaluate(fn, arg);
const overlayState = (app) =>
  bw(app, ({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find((x) => !/#\/(settings|region)/.test(x.webContents.getURL()));
    const wp = w.webContents.getLastWebPreferences?.() ?? {};
    return {
      bounds: w.getBounds(),
      onTop: w.isAlwaysOnTop(),
      opacity: w.getOpacity(),
      resizable: w.isResizable(),
      visible: w.isVisible(),
      url: w.webContents.getURL(),
      contextIsolation: wp.contextIsolation,
      nodeIntegration: wp.nodeIntegration,
      sandbox: wp.sandbox,
      webSecurity: wp.webSecurity,
    };
  });

console.log(`ChessVision e2e (userData ${userData})`);
let app = await launch();
let win = await overlayOf(app);

async function until(fn, ms = 10_000) {
  const end = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v || Date.now() > end) return v;
    await new Promise((r) => setTimeout(r, 100));
  }
}

await step("overlay window opens at 430x680, always on top, resizable", async () => {
  await until(async () => (await overlayState(app)).visible);
  const s = await overlayState(app);
  assert.equal(s.bounds.width, 430);
  assert.equal(s.bounds.height, 680);
  assert.equal(s.onTop, true);
  assert.equal(s.resizable, true);
  assert.equal(s.visible, true);
  assert.match(s.url, /^app:\/\/chessvision\/index\.html/);
});

await step("renderer is isolated: no Node, sandboxed, narrow bridge", async () => {
  const s = await overlayState(app);
  assert.equal(s.contextIsolation, true);
  assert.equal(s.nodeIntegration, false);
  assert.equal(s.sandbox, true);
  assert.notEqual(s.webSecurity, false);
  const probe = await win.evaluate(() => ({
    require: typeof window.require,
    process: typeof window.process,
    bridgeKeys: Object.keys(window.chessvision || {}).sort(),
    ipcRenderer: typeof window.ipcRenderer,
  }));
  assert.equal(probe.require, "undefined");
  assert.equal(probe.process, "undefined");
  assert.equal(probe.ipcRenderer, "undefined");
  assert.ok(probe.bridgeKeys.includes("getPrefs"));
  assert.ok(!probe.bridgeKeys.some((k) => /invoke|send|exec|eval/i.test(k)), `unexpected bridge keys: ${probe.bridgeKeys}`);
});

await step("content security policy and navigation lock-down", async () => {
  const popup = await win.evaluate(() => window.open("https://example.com", "_blank"));
  assert.equal(popup, null);
  const windows = await bw(app, ({ BrowserWindow }) => BrowserWindow.getAllWindows().length);
  assert.equal(windows, 1);
  const inline = await win.evaluate(async () => {
    const s = document.createElement("script");
    s.textContent = "window.__inlineRan = true";
    document.head.appendChild(s);
    await new Promise((r) => setTimeout(r, 50));
    return window.__inlineRan === true;
  });
  assert.equal(inline, false, "CSP must block injected inline scripts");
  // The page's CSP comes from the app:// protocol handler; check the served header itself.
  const headers = await bw(app, async ({ net }) => {
    const r = await net.fetch("app://chessvision/index.html");
    return { csp: r.headers.get("content-security-policy"), nosniff: r.headers.get("x-content-type-options") };
  });
  assert.match(headers.csp, /script-src 'self'(;|$)/);
  assert.doesNotMatch(headers.csp, /unsafe-eval/);
  assert.match(headers.csp, /object-src 'none'/);
  assert.equal(headers.nosniff, "nosniff");
  const traversal = await bw(app, async ({ net }) => (await net.fetch("app://chessvision/..%2f..%2fpackage.json")).status);
  assert.ok(traversal >= 400, `path traversal must be refused (got ${traversal})`);
});

await step("IPC rejects invalid input", async () => {
  const err = await win.evaluate(() => window.chessvision.setPrefs({ opacity: 5 }).then(() => null, (e) => String(e)));
  assert.ok(err && /invalid|Opacity|too_big|less than/i.test(err), `expected a validation error, got ${err}`);
  const ext = await win.evaluate(() => window.chessvision.openExternal("https://evil.example/").then(() => null, (e) => String(e)));
  assert.ok(ext, "non-allowlisted URLs must be refused");
  const key = await win.evaluate(() => window.chessvision.setApiKey("not-a-key").then(() => null, (e) => String(e)));
  assert.ok(key, "malformed API keys must be refused");
});

await step("backend starts and the setup wizard appears", async () => {
  await win.getByTestId("setup-wizard").waitFor({ timeout: 90_000 });
  await win.getByText("engine").first().waitFor();
  const info = await win.evaluate(() => window.chessvision.backendInfo());
  assert.equal(info.state, "ready");
  assert.match(info.baseUrl, /^http:\/\/127\.0\.0\.1:\d+$/);
  await win.screenshot({ path: path.join(shots, "e2e-01-wizard.png") });
});

await step("setup wizard completes with a real engine analysis", async () => {
  await win.getByRole("checkbox").check();
  for (let i = 0; i < 6; i++) await win.getByRole("button", { name: /Next/ }).click();
  await win.getByRole("button", { name: "Analyze sample" }).click();
  await win.getByText("Best move").waitFor({ timeout: 60_000 });
  await win.getByRole("button", { name: /Finish/ }).click();
  await win.getByRole("tab", { name: "Live" }).waitFor();
});

await step("title bar toggles always-on-top and compact mode", async () => {
  await win.getByRole("button", { name: "Stop keeping on top" }).click();
  await win.waitForTimeout(200);
  assert.equal((await overlayState(app)).onTop, false);
  await win.getByRole("button", { name: "Keep on top" }).click();
  await win.waitForTimeout(200);
  assert.equal((await overlayState(app)).onTop, true);
  await win.getByRole("button", { name: "Compact" }).click();
  await win.getByTestId("compact").waitFor();
  await win.waitForTimeout(300);
  assert.equal((await overlayState(app)).bounds.height, 136);
  await win.screenshot({ path: path.join(shots, "e2e-02-compact.png") });
  await win.getByRole("button", { name: "Expand" }).click();
  await win.waitForTimeout(300);
  assert.equal((await overlayState(app)).bounds.height, 680);
});

await step("opacity changes and is clamped to a usable minimum", async () => {
  await win.evaluate(() => window.chessvision.setPrefs({ opacity: 0.6 }));
  assert.ok(Math.abs((await overlayState(app)).opacity - 0.6) < 0.02);
  const low = await win.evaluate(() => window.chessvision.setPrefs({ opacity: 0.1 }).then(() => "accepted", () => "rejected"));
  assert.equal(low, "rejected");
  await win.evaluate(() => window.chessvision.setPrefs({ opacity: 0.97 }));
});

await step("manual position gets Stockfish analysis with arrows", async () => {
  await win.getByRole("button", { name: "FEN" }).click();
  const fenBox = win.getByLabel("FEN", { exact: true });
  await fenBox.fill("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3");
  await fenBox.press("Enter");
  await win.getByText("Legal position").waitFor({ timeout: 10_000 });
  await win.getByRole("button", { name: "Analyze", exact: true }).click();
  await win.getByTestId("best-move").waitFor({ timeout: 60_000 });
  assert.ok((await win.getByTestId(/^arrow-/).count()) >= 1);
  await win.screenshot({ path: path.join(shots, "e2e-03-live.png") });
});

await step("screen capture of a real on-screen board fails closed in an unknown window", async () => {
  // Put a chessboard on the screen in a plain window that is not a known analysis page.
  const api = await win.evaluate(async () => {
    const info = await window.chessvision.backendInfo();
    return info;
  });
  const sample = await win.evaluate(async (info) => {
    const r = await fetch(`${info.baseUrl}/api/vision/sample-board?theme=green`, { headers: { "X-ChessVision-Token": info.token } });
    return r.json();
  }, api);
  await bw(
    app,
    ({ BrowserWindow }, img) => {
      const w = new BrowserWindow({ x: 470, y: 40, width: 420, height: 420, frame: false, show: true, title: "Board", webPreferences: { sandbox: true } });
      w.loadURL(`data:text/html,<body style="margin:0;background:%23222"><img src="${img}" style="width:400px;height:400px;margin:10px"></body>`);
      global.__boardWin = w;
    },
    sample.image,
  );
  await win.waitForTimeout(1500);
  await win.evaluate(() => window.chessvision.setPrefs({ lastRegion: { left: 470, top: 40, width: 420, height: 420 } }));
  await win.getByRole("button", { name: "Capture" }).click();
  await win.getByTestId("safety-banner").waitFor({ timeout: 30_000 });
  assert.equal(await win.getByTestId("best-move").count(), 0, "no recommendation may be shown");
  assert.equal(await win.getByTestId(/^arrow-/).count(), 0, "no arrows may be shown");
  const fen = await win.locator("svg[data-fen]").first().getAttribute("data-fen");
  assert.equal(fen.split(" ")[0], sample.fen.split(" ")[0], "recognition keeps working while suggestions are off");
  await win.screenshot({ path: path.join(shots, "e2e-04-fail-closed.png") });
  await bw(app, () => global.__boardWin?.destroy());
});

await step("window position persists across restarts", async () => {
  await bw(app, ({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find((x) => !/#\/(settings|region)/.test(x.webContents.getURL()));
    w.setBounds({ x: 120, y: 60, width: 430, height: 680 });
  });
  await win.waitForTimeout(800); // debounced save
  await app.close();
  const prefs = JSON.parse(fs.readFileSync(path.join(userData, "overlay-prefs.json"), "utf8"));
  assert.equal(prefs.bounds.x, 120);
  app = await launch();
  win = await overlayOf(app);
  await win.waitForTimeout(500);
  const s = await overlayState(app);
  assert.equal(s.bounds.x, 120);
  assert.equal(s.bounds.y, 60);
});

await step("settings window opens as a separate, isolated window", async () => {
  await win.getByRole("tab", { name: "Live" }).waitFor({ timeout: 90_000 });
  const pagePromise = app.waitForEvent("window");
  await win.getByRole("button", { name: "Settings" }).click();
  const settings = await pagePromise;
  await settings.waitForLoadState("domcontentloaded");
  assert.match(settings.url(), /#\/settings/);
  await settings.getByText("Restart engine").waitFor({ timeout: 30_000 });
  await settings.getByRole("button", { name: "Fair play" }).click();
  await settings.getByText("Window guardian").waitFor();
  await settings.screenshot({ path: path.join(shots, "e2e-05-settings.png") });
  const noNode = await settings.evaluate(() => typeof window.require === "undefined" && typeof window.process === "undefined");
  assert.equal(noNode, true);
});

await step("quitting stops the backend process", async () => {
  const info = await win.evaluate(() => window.chessvision.backendInfo());
  await app.close();
  let alive = true;
  for (let i = 0; i < 40 && alive; i++) {
    try {
      await fetch(`${info.baseUrl}/api/health`, { signal: AbortSignal.timeout(500) });
      await new Promise((r) => setTimeout(r, 250));
    } catch {
      alive = false;
    }
  }
  assert.equal(alive, false, "backend must exit with the app");
});

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} e2e checks passed. Screenshots: ${shots}`);
if (failed.length) {
  try {
    await app.close();
  } catch {
    /* already closed */
  }
  process.exit(1);
}
