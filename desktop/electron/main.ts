/** ChessVision AI - Electron main process. */
import { app, BrowserWindow, globalShortcut, ipcMain, IpcMainInvokeEvent, net, protocol, session, shell } from "electron";
import path from "node:path";
import { pathToFileURL } from "node:url";

import { BackendManager } from "./backend";
import { clearApiKey, encryptionAvailable, looksLikeAnthropicKey, resolveApiKey, saveApiKey } from "./credentials";
import { ApiKeyInput, ExternalUrl, isAllowedExternal, OpenSettings, PrefsPatch, RegionResult } from "./ipc-schemas";
import { PrefStore } from "./store";
import { applyPrefs, createOverlay, createRegionSelector, createSettingsWindow, isTrustedUrl, toPhysical } from "./windows";

const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self' http://127.0.0.1:* ws://127.0.0.1:*",
  "object-src 'none'",
  "base-uri 'none'",
  "frame-ancestors 'none'",
  "form-action 'none'",
].join("; ");

protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } },
]);

if (process.env.CHESSVISION_NO_SANDBOX === "1") app.commandLine.appendSwitch("no-sandbox"); // CI containers only
if (process.env.CHESSVISION_USER_DATA) app.setPath("userData", process.env.CHESSVISION_USER_DATA);

let overlay: BrowserWindow | null = null;
let settingsWin: BrowserWindow | null = null;
let regionPending: ((r: unknown) => void) | null = null;
let regionWin: BrowserWindow | null = null;
let store: PrefStore;
let backend: BackendManager;
let quitting = false;

function rendererDir(): string {
  return path.join(__dirname, "..", "dist", "renderer");
}

function registerAppProtocol(): void {
  const root = rendererDir();
  protocol.handle("app", async (req) => {
    const url = new URL(req.url);
    if (url.host !== "chessvision") return new Response("not found", { status: 404 });
    const rel = decodeURIComponent(url.pathname).replace(/^\/+/, "") || "index.html";
    const file = path.normalize(path.join(root, rel));
    if (!file.startsWith(root + path.sep)) return new Response("forbidden", { status: 403 });
    const res = await net.fetch(pathToFileURL(file).toString());
    const headers = new Headers(res.headers);
    headers.set("Content-Security-Policy", CSP);
    headers.set("X-Content-Type-Options", "nosniff");
    return new Response(res.body, { status: res.status, headers });
  });
}

function broadcast(channel: string, payload: unknown): void {
  for (const w of BrowserWindow.getAllWindows()) if (!w.isDestroyed()) w.webContents.send(channel, payload);
}

/** IPC handler that rejects messages from anything but our own pages. */
function handle<T>(channel: string, fn: (e: IpcMainInvokeEvent, arg: unknown) => T | Promise<T>): void {
  ipcMain.handle(channel, async (e, arg) => {
    const url = e.senderFrame?.url ?? "";
    if (!isTrustedUrl(url)) throw new Error("untrusted sender");
    return fn(e, arg);
  });
}

function registerShortcut(accel: string, previous?: string): boolean {
  if (previous) globalShortcut.unregister(previous);
  try {
    return globalShortcut.register(accel, () => {
      if (!overlay) return;
      if (overlay.isVisible() && !overlay.isMinimized()) overlay.hide();
      else {
        overlay.show();
        overlay.focus();
      }
    });
  } catch {
    return false;
  }
}

function credentialStatus() {
  const { key, source } = resolveApiKey();
  return { hasKey: !!key, source, encryptionAvailable: encryptionAvailable() };
}

function registerIpc(): void {
  handle("app:info", () => ({
    version: app.getVersion(),
    platform: process.platform,
    isPackaged: app.isPackaged,
    dataDir: app.getPath("userData"),
    electron: process.versions.electron,
  }));
  handle("backend:info", () => backend.status);
  handle("backend:restart", async () => {
    await backend.stop();
    return backend.start();
  });
  handle("overlay:get-prefs", () => store.get());
  handle("overlay:set-prefs", (_e, arg) => {
    const patch = PrefsPatch.parse(arg);
    const prev = store.get();
    if (patch.toggleShortcut && patch.toggleShortcut !== prev.toggleShortcut) {
      if (!registerShortcut(patch.toggleShortcut, prev.toggleShortcut)) {
        registerShortcut(prev.toggleShortcut);
        throw new Error(`The shortcut ${patch.toggleShortcut} could not be registered.`);
      }
    }
    const next = store.set(patch);
    if (overlay && !overlay.isDestroyed()) applyPrefs(overlay, prev, next);
    broadcast("prefs:changed", next);
    return next;
  });
  handle("window:minimize", (e) => BrowserWindow.fromWebContents(e.sender)?.minimize());
  handle("window:close", (e) => {
    const w = BrowserWindow.fromWebContents(e.sender);
    if (w === overlay) app.quit();
    else w?.close();
  });
  handle("window:hide-overlay", () => overlay?.hide());
  handle("settings:open", (_e, arg) => {
    const { section } = OpenSettings.parse(arg) ?? {};
    if (settingsWin && !settingsWin.isDestroyed()) {
      settingsWin.show();
      settingsWin.focus();
      if (section) settingsWin.webContents.send("settings:section", section);
      return;
    }
    settingsWin = createSettingsWindow(store, overlay, section);
    settingsWin.on("closed", () => (settingsWin = null));
  });
  handle("region:select", async () => {
    if (regionWin && !regionWin.isDestroyed()) regionWin.close();
    const { win, display } = createRegionSelector();
    regionWin = win;
    const result = await new Promise<unknown>((resolve) => {
      regionPending = resolve;
      win.on("closed", () => resolve(null));
    });
    regionPending = null;
    if (!win.isDestroyed()) win.close();
    regionWin = null;
    const rect = RegionResult.parse(result);
    if (!rect) return null;
    const physical = toPhysical(rect, display, overlay ?? undefined);
    store.set({ lastRegion: physical });
    return physical;
  });
  handle("region:result", (e, arg) => {
    if (!regionWin || e.sender !== regionWin.webContents) throw new Error("no selection in progress");
    regionPending?.(RegionResult.parse(arg));
  });
  handle("credentials:status", () => credentialStatus());
  handle("credentials:set", async (_e, arg) => {
    const { key } = ApiKeyInput.parse(arg);
    if (!looksLikeAnthropicKey(key)) throw new Error("That does not look like an Anthropic API key (it should start with sk-ant-).");
    saveApiKey(key);
    await backend.pushCredentials(key.trim());
    return credentialStatus();
  });
  handle("credentials:clear", async () => {
    clearApiKey();
    const { key } = resolveApiKey(); // an environment key may still apply
    await backend.pushCredentials(key);
    return credentialStatus();
  });
  handle("shell:open-external", (_e, arg) => {
    const { url } = ExternalUrl.parse(arg);
    if (!isAllowedExternal(url)) throw new Error("This link is not allowed.");
    return shell.openExternal(url);
  });
  handle("shell:open-data-dir", () => shell.openPath(app.getPath("userData")));
}

async function boot(): Promise<void> {
  store = new PrefStore();
  registerAppProtocol();
  // Deny every permission request (camera, notifications, geolocation, ...).
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  session.defaultSession.setPermissionCheckHandler(() => false);

  backend = new BackendManager(() => resolveApiKey().key);
  backend.on("status", (s) => broadcast("backend:status", s));
  registerIpc();

  overlay = createOverlay(store);
  overlay.on("close", () => {
    quitting = true;
  });
  overlay.on("closed", () => {
    overlay = null;
    if (!quitting) app.quit();
    else app.quit();
  });
  registerShortcut(store.get().toggleShortcut);
  void backend.start();
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (overlay) {
      overlay.show();
      overlay.focus();
    }
  });
  app.whenReady().then(boot);
  app.on("web-contents-created", (_e, contents) => {
    contents.on("will-navigate", (ev, url) => {
      if (!isTrustedUrl(url)) ev.preventDefault();
    });
  });
  app.on("window-all-closed", () => app.quit());
  let cleaned = false;
  app.on("before-quit", (e) => {
    if (cleaned) return;
    e.preventDefault();
    cleaned = true;
    quitting = true;
    globalShortcut.unregisterAll();
    store?.flush();
    (backend ? backend.stop() : Promise.resolve()).finally(() => app.quit());
  });
}
