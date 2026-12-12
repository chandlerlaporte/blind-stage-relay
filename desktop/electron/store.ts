/** Small JSON preference store for window/overlay state (no secrets). */
import { app } from "electron";
import fs from "node:fs";
import path from "node:path";

export interface Bounds { x: number; y: number; width: number; height: number }

export interface OverlayPrefs {
  bounds: Bounds | null;
  expandedHeight: number;
  opacity: number; // 0.35 .. 1
  alwaysOnTop: boolean;
  compact: boolean;
  contentProtection: boolean;
  toggleShortcut: string;
  lastRegion: { left: number; top: number; width: number; height: number; displayId?: number } | null;
  settingsBounds: Bounds | null;
}

export const DEFAULT_PREFS: OverlayPrefs = {
  bounds: null,
  expandedHeight: 680,
  opacity: 0.97,
  alwaysOnTop: true,
  compact: false,
  contentProtection: true,
  toggleShortcut: "CommandOrControl+Shift+Space",
  lastRegion: null,
  settingsBounds: null,
};

export class PrefStore {
  private file: string;
  private data: OverlayPrefs;
  private timer: NodeJS.Timeout | null = null;

  constructor(dir = app.getPath("userData")) {
    this.file = path.join(dir, "overlay-prefs.json");
    this.data = { ...DEFAULT_PREFS };
    try {
      const raw = JSON.parse(fs.readFileSync(this.file, "utf8"));
      this.data = sanitize({ ...DEFAULT_PREFS, ...raw });
    } catch {
      /* first launch or corrupt file: defaults */
    }
  }

  get(): OverlayPrefs {
    return { ...this.data };
  }

  set(patch: Partial<OverlayPrefs>): OverlayPrefs {
    this.data = sanitize({ ...this.data, ...patch });
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), 300);
    return this.get();
  }

  flush(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = this.file + ".tmp";
      fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2));
      fs.renameSync(tmp, this.file);
    } catch (err) {
      console.error("could not save overlay prefs", err);
    }
  }
}

export function sanitize(p: OverlayPrefs): OverlayPrefs {
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Number.isFinite(v) ? v : lo));
  return {
    ...p,
    opacity: clamp(p.opacity, 0.35, 1),
    expandedHeight: clamp(p.expandedHeight, 420, 1600),
    alwaysOnTop: !!p.alwaysOnTop,
    compact: !!p.compact,
    contentProtection: !!p.contentProtection,
    toggleShortcut: typeof p.toggleShortcut === "string" && p.toggleShortcut.length < 64 ? p.toggleShortcut : DEFAULT_PREFS.toggleShortcut,
  };
}
