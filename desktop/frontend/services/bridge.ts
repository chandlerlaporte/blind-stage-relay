/** Typed access to the preload bridge, with a browser fallback for UI development and tests. */
import type { BackendInfo, CredentialStatus, OverlayPrefs, Region } from "./types";

export interface Bridge {
  appInfo(): Promise<{ version: string; platform: string; isPackaged: boolean; dataDir: string; electron: string }>;
  backendInfo(): Promise<BackendInfo>;
  restartBackend(): Promise<BackendInfo>;
  getPrefs(): Promise<OverlayPrefs>;
  setPrefs(patch: Partial<OverlayPrefs>): Promise<OverlayPrefs>;
  minimize(): Promise<void>;
  close(): Promise<void>;
  hideOverlay(): Promise<void>;
  openSettings(section?: string): Promise<void>;
  selectRegion(): Promise<(Region & { displayId?: number }) | null>;
  submitRegion(rect: { x: number; y: number; width: number; height: number } | null): Promise<void>;
  credentialStatus(): Promise<CredentialStatus>;
  setApiKey(key: string): Promise<CredentialStatus>;
  clearApiKey(): Promise<CredentialStatus>;
  openExternal(url: string): Promise<void>;
  openDataDir(): Promise<void>;
  on(channel: "backend:status" | "prefs:changed" | "settings:section", cb: (payload: unknown) => void): () => void;
}

declare global {
  interface Window {
    chessvision?: Bridge;
  }
}

let prefs: OverlayPrefs = { opacity: 0.97, alwaysOnTop: true, compact: false, contentProtection: true, toggleShortcut: "CommandOrControl+Shift+Space", lastRegion: null };

/** Used when the UI runs in a normal browser (vite dev server) against a dev backend. */
const browserFallback: Bridge = {
  appInfo: async () => ({ version: "dev", platform: "browser", isPackaged: false, dataDir: "", electron: "" }),
  backendInfo: async () => ({
    state: "ready",
    baseUrl: (import.meta.env.VITE_BACKEND_URL as string | undefined) ?? "http://127.0.0.1:8765",
    token: (import.meta.env.VITE_BACKEND_TOKEN as string | undefined) ?? "dev-token",
    restarts: 0,
  }),
  restartBackend: async () => browserFallback.backendInfo(),
  getPrefs: async () => prefs,
  setPrefs: async (p) => (prefs = { ...prefs, ...p }),
  minimize: async () => undefined,
  close: async () => undefined,
  hideOverlay: async () => undefined,
  openSettings: async (section) => {
    window.open(`#/settings${section ? `?section=${section}` : ""}`, "_blank");
  },
  selectRegion: async () => null,
  submitRegion: async () => undefined,
  credentialStatus: async () => ({ hasKey: false, source: null, encryptionAvailable: false }),
  setApiKey: async () => {
    throw new Error("API keys can only be stored in the desktop app.");
  },
  clearApiKey: async () => ({ hasKey: false, source: null, encryptionAvailable: false }),
  openExternal: async (url) => {
    window.open(url, "_blank", "noopener");
  },
  openDataDir: async () => undefined,
  on: () => () => undefined,
};

export const bridge: Bridge = typeof window !== "undefined" && window.chessvision ? window.chessvision : browserFallback;
export const inElectron = typeof window !== "undefined" && !!window.chessvision;
