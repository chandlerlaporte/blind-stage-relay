/** Overlay window preferences, persisted by the main process. */
import { useCallback, useEffect, useState } from "react";

import { bridge } from "../services/bridge";
import type { OverlayPrefs } from "../services/types";

export function usePrefs() {
  const [prefs, setPrefs] = useState<OverlayPrefs | null>(null);
  useEffect(() => {
    let alive = true;
    void bridge.getPrefs().then((p) => alive && setPrefs(p)).catch(() => undefined);
    const off = bridge.on("prefs:changed", (p) => setPrefs(p as OverlayPrefs));
    return () => {
      alive = false;
      off();
    };
  }, []);
  const update = useCallback(async (patch: Partial<OverlayPrefs>) => {
    setPrefs((p) => (p ? { ...p, ...patch } : p));
    try {
      setPrefs(await bridge.setPrefs(patch));
    } catch {
      setPrefs(await bridge.getPrefs());
    }
  }, []);
  return { prefs, update };
}
