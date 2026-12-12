/**
 * Preload bridge. Exposes a narrow, typed API; no Node.js primitives reach the page.
 */
import { contextBridge, ipcRenderer, IpcRendererEvent } from "electron";

const EVENTS = new Set(["backend:status", "prefs:changed", "settings:section"]);

const api = {
  appInfo: () => ipcRenderer.invoke("app:info"),
  backendInfo: () => ipcRenderer.invoke("backend:info"),
  restartBackend: () => ipcRenderer.invoke("backend:restart"),
  getPrefs: () => ipcRenderer.invoke("overlay:get-prefs"),
  setPrefs: (patch: Record<string, unknown>) => ipcRenderer.invoke("overlay:set-prefs", patch),
  minimize: () => ipcRenderer.invoke("window:minimize"),
  close: () => ipcRenderer.invoke("window:close"),
  hideOverlay: () => ipcRenderer.invoke("window:hide-overlay"),
  openSettings: (section?: string) => ipcRenderer.invoke("settings:open", section ? { section } : undefined),
  selectRegion: () => ipcRenderer.invoke("region:select"),
  submitRegion: (rect: { x: number; y: number; width: number; height: number } | null) => ipcRenderer.invoke("region:result", rect),
  credentialStatus: () => ipcRenderer.invoke("credentials:status"),
  setApiKey: (key: string) => ipcRenderer.invoke("credentials:set", { key }),
  clearApiKey: () => ipcRenderer.invoke("credentials:clear"),
  openExternal: (url: string) => ipcRenderer.invoke("shell:open-external", { url }),
  openDataDir: () => ipcRenderer.invoke("shell:open-data-dir"),
  on: (channel: string, cb: (payload: unknown) => void) => {
    if (!EVENTS.has(channel)) throw new Error(`unknown event ${channel}`);
    const listener = (_e: IpcRendererEvent, payload: unknown) => cb(payload);
    ipcRenderer.on(channel, listener);
    return () => ipcRenderer.removeListener(channel, listener);
  },
};

contextBridge.exposeInMainWorld("chessvision", api);
export type ChessVisionBridge = typeof api;
