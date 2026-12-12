/** Overlay, settings and region-selector windows with hardened web preferences. */
import { BrowserWindow, Rectangle, screen, shell, WebContents } from "electron";
import path from "node:path";

import { OverlayPrefs, PrefStore } from "./store";

export const APP_ORIGIN = "app://chessvision";
export const COMPACT_HEIGHT = 136;
export const OVERLAY_SIZE = { width: 430, height: 680 };

export function rendererUrl(hash: string): string {
  const dev = process.env.VITE_DEV_SERVER_URL;
  return dev ? `${dev.replace(/\/$/, "")}/#${hash}` : `${APP_ORIGIN}/index.html#${hash}`;
}

export function isTrustedUrl(url: string): boolean {
  const dev = process.env.VITE_DEV_SERVER_URL;
  return url.startsWith(APP_ORIGIN + "/") || (!!dev && url.startsWith(dev));
}

function secure(contents: WebContents): void {
  contents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) void shell.openExternal(url);
    return { action: "deny" };
  });
  contents.on("will-navigate", (e, url) => {
    if (!isTrustedUrl(url)) e.preventDefault();
  });
  contents.on("will-attach-webview", (e) => e.preventDefault());
}

function webPreferences() {
  return {
    preload: path.join(__dirname, "preload.js"),
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    webSecurity: true,
    allowRunningInsecureContent: false,
    spellcheck: false,
    devTools: !!process.env.VITE_DEV_SERVER_URL || process.env.CHESSVISION_DEVTOOLS === "1",
  };
}

function onScreen(b: Rectangle): boolean {
  return screen.getAllDisplays().some((d) => {
    const a = d.workArea;
    return b.x + 60 < a.x + a.width && b.x + b.width - 60 > a.x && b.y >= a.y - 10 && b.y + 40 < a.y + a.height;
  });
}

export function createOverlay(store: PrefStore): BrowserWindow {
  const prefs = store.get();
  const area = screen.getPrimaryDisplay().workArea;
  let bounds: Rectangle = {
    width: OVERLAY_SIZE.width,
    height: prefs.compact ? COMPACT_HEIGHT : prefs.expandedHeight,
    x: area.x + area.width - OVERLAY_SIZE.width - 24,
    y: area.y + 24,
  };
  if (prefs.bounds && onScreen(prefs.bounds)) bounds = { ...prefs.bounds, height: prefs.compact ? COMPACT_HEIGHT : prefs.bounds.height };

  const win = new BrowserWindow({
    ...bounds,
    minWidth: 360,
    minHeight: prefs.compact ? COMPACT_HEIGHT : 420,
    maxHeight: prefs.compact ? COMPACT_HEIGHT : 10000,
    frame: false,
    transparent: true,
    backgroundColor: "#00000000",
    resizable: true,
    alwaysOnTop: prefs.alwaysOnTop,
    title: "ChessVision AI",
    show: false,
    hasShadow: true,
    roundedCorners: true,
    webPreferences: webPreferences(),
  });
  if (prefs.alwaysOnTop) win.setAlwaysOnTop(true, "floating");
  win.setOpacity(prefs.opacity);
  // Keep the overlay out of screenshots and screen sharing (and out of our own captures).
  win.setContentProtection(prefs.contentProtection);
  secure(win.webContents);

  const saveBounds = () => {
    if (win.isDestroyed() || win.isMinimized()) return;
    const b = win.getBounds();
    const p = store.get();
    // While compact (or mid-toggle) keep the remembered expanded height.
    store.set({ bounds: b, expandedHeight: p.compact || b.height === COMPACT_HEIGHT ? p.expandedHeight : b.height });
  };
  // "moved"/"resized" only fire on Windows and macOS; "move"/"resize" fire everywhere, so debounce them.
  const onChange = debounce(saveBounds, 250);
  win.on("move", onChange);
  win.on("resize", onChange);
  win.once("ready-to-show", () => win.show());
  void win.loadURL(rendererUrl("/overlay"));
  return win;
}

export function applyPrefs(win: BrowserWindow, prev: OverlayPrefs, next: OverlayPrefs): void {
  if (prev.opacity !== next.opacity) win.setOpacity(next.opacity);
  if (prev.alwaysOnTop !== next.alwaysOnTop) win.setAlwaysOnTop(next.alwaysOnTop, "floating");
  if (prev.contentProtection !== next.contentProtection) win.setContentProtection(next.contentProtection);
  if (prev.compact !== next.compact) {
    const b = win.getBounds();
    if (next.compact) {
      win.setMinimumSize(360, COMPACT_HEIGHT);
      win.setMaximumSize(10000, COMPACT_HEIGHT);
      win.setBounds({ ...b, height: COMPACT_HEIGHT });
    } else {
      win.setMaximumSize(10000, 10000);
      win.setMinimumSize(360, 420);
      win.setBounds({ ...b, height: next.expandedHeight });
    }
  }
}

export function createSettingsWindow(store: PrefStore, parent: BrowserWindow | null, section?: string): BrowserWindow {
  const p = store.get();
  const win = new BrowserWindow({
    width: p.settingsBounds?.width ?? 760,
    height: p.settingsBounds?.height ?? 720,
    x: p.settingsBounds && onScreen(p.settingsBounds) ? p.settingsBounds.x : undefined,
    y: p.settingsBounds && onScreen(p.settingsBounds) ? p.settingsBounds.y : undefined,
    minWidth: 620,
    minHeight: 480,
    title: "ChessVision AI - Settings",
    backgroundColor: "#111315",
    show: false,
    autoHideMenuBar: true,
    parent: undefined,
    webPreferences: webPreferences(),
  });
  void parent;
  win.removeMenu();
  secure(win.webContents);
  const save = debounce(() => !win.isDestroyed() && store.set({ settingsBounds: win.getBounds() }), 250);
  win.on("move", save);
  win.on("resize", save);
  win.once("ready-to-show", () => win.show());
  void win.loadURL(rendererUrl(`/settings${section ? `?section=${section}` : ""}`));
  return win;
}

/** Full-screen transparent window on the display under the cursor for drawing the capture region. */
export function createRegionSelector(): { win: BrowserWindow; display: Electron.Display } {
  const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  const win = new BrowserWindow({
    ...display.bounds,
    frame: false,
    transparent: true,
    backgroundColor: "#00000000",
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    movable: false,
    fullscreenable: false,
    hasShadow: false,
    show: false,
    title: "ChessVision AI - Select board region",
    webPreferences: webPreferences(),
  });
  win.setAlwaysOnTop(true, "screen-saver");
  secure(win.webContents);
  win.once("ready-to-show", () => {
    win.show();
    win.focus();
  });
  void win.loadURL(rendererUrl("/region"));
  return { win, display };
}

/** Convert a DIP rectangle (relative to the display) to physical screen pixels for capture. */
export function toPhysical(rect: { x: number; y: number; width: number; height: number }, display: Electron.Display, win?: BrowserWindow) {
  const abs = { x: Math.round(display.bounds.x + rect.x), y: Math.round(display.bounds.y + rect.y), width: Math.round(rect.width), height: Math.round(rect.height) };
  if (process.platform === "win32") {
    const r = screen.dipToScreenRect(win ?? null, abs);
    return { left: r.x, top: r.y, width: r.width, height: r.height, displayId: display.id };
  }
  const s = display.scaleFactor || 1;
  return {
    left: Math.round(display.bounds.x * s + rect.x * s),
    top: Math.round(display.bounds.y * s + rect.y * s),
    width: Math.round(rect.width * s),
    height: Math.round(rect.height * s),
    displayId: display.id,
  };
}

function debounce(fn: () => void, ms: number): () => void {
  let t: NodeJS.Timeout | null = null;
  return () => {
    if (t) clearTimeout(t);
    t = setTimeout(() => {
      t = null;
      fn();
    }, ms);
  };
}
