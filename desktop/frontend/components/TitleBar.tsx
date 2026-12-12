/** Frameless window chrome: drag region, health dots and window controls. */
import { ChevronsDownUp, ChevronsUpDown, EyeOff, Minus, Pin, PinOff, Settings, SunDim, X } from "lucide-react";
import { useState } from "react";

import type { OverlayPrefs, Status } from "../services/types";
import { cx, IconButton } from "./ui";

function Dot({ ok, warn, label }: { ok: boolean; warn?: boolean; label: string }) {
  return (
    <span className="flex items-center gap-1" title={label}>
      <span className={cx("h-1.5 w-1.5 rounded-full", ok ? "bg-good" : warn ? "bg-warn" : "bg-bad")} aria-hidden />
      <span className="sr-only">{label}</span>
    </span>
  );
}

export function StatusDots({ connected, status }: { connected: boolean; status: Status | null }) {
  const engineOk = !!status?.engine.running;
  const aiOk = !!status?.ai.available;
  return (
    <div className="flex items-center gap-2 text-[10.5px] text-ink-3" data-testid="status-dots">
      <span className="flex items-center gap-1">
        <Dot ok={connected} label={connected ? "Backend connected" : "Backend not connected"} /> core
      </span>
      <span className="flex items-center gap-1">
        <Dot ok={engineOk} label={engineOk ? `Engine: ${status?.engine.name ?? "Stockfish"}` : `Engine not running${status?.engine.error ? `: ${status.engine.error}` : ""}`} /> engine
      </span>
      <span className="flex items-center gap-1">
        <Dot ok={aiOk} warn label={aiOk ? "Claude available" : `Claude unavailable: ${status?.ai.message ?? status?.ai.reason ?? "not configured"}`} /> claude
      </span>
    </div>
  );
}

interface Props {
  connected: boolean;
  status: Status | null;
  prefs: OverlayPrefs | null;
  onPrefs: (patch: Partial<OverlayPrefs>) => void;
  onSettings: () => void;
  onMinimize: () => void;
  onHide: () => void;
  onClose: () => void;
}

export function TitleBar({ connected, status, prefs, onPrefs, onSettings, onMinimize, onHide, onClose }: Props) {
  const [showOpacity, setShowOpacity] = useState(false);
  const compact = !!prefs?.compact;
  const onTop = prefs?.alwaysOnTop ?? true;
  return (
    <div className="drag relative flex h-9 shrink-0 items-center gap-2 border-b border-line px-2.5 select-none">
      <div className="flex items-center gap-1.5">
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden>
          <rect x="1" y="1" width="6" height="6" fill="#e8eaed" />
          <rect x="9" y="9" width="6" height="6" fill="#e8eaed" />
          <rect x="9" y="1" width="6" height="6" fill="#338ced" />
          <rect x="1" y="9" width="6" height="6" fill="#53c556" />
        </svg>
        <span className="text-[12px] font-semibold tracking-wide">ChessVision</span>
      </div>
      <StatusDots connected={connected} status={status} />
      <div className="no-drag ml-auto flex items-center">
        <IconButton label="Opacity" onClick={() => setShowOpacity((v) => !v)} aria-expanded={showOpacity}>
          <SunDim size={14} />
        </IconButton>
        <IconButton label={onTop ? "Stop keeping on top" : "Keep on top"} onClick={() => onPrefs({ alwaysOnTop: !onTop })} aria-pressed={onTop}>
          {onTop ? <Pin size={14} /> : <PinOff size={14} />}
        </IconButton>
        <IconButton label={compact ? "Expand" : "Compact"} onClick={() => onPrefs({ compact: !compact })}>
          {compact ? <ChevronsUpDown size={14} /> : <ChevronsDownUp size={14} />}
        </IconButton>
        <IconButton label="Settings" onClick={onSettings}>
          <Settings size={14} />
        </IconButton>
        <IconButton label={`Hide (${prefs?.toggleShortcut ?? "shortcut"})`} onClick={onHide}>
          <EyeOff size={14} />
        </IconButton>
        <IconButton label="Minimize" onClick={onMinimize}>
          <Minus size={14} />
        </IconButton>
        <IconButton label="Quit" onClick={onClose} className="hover:bg-bad-fill/70 hover:text-white">
          <X size={14} />
        </IconButton>
      </div>
      {showOpacity && prefs && (
        <div className="no-drag absolute right-2 top-9 z-30 flex items-center gap-2 rounded-md border border-line-2 bg-panel-2 px-3 py-2 shadow-xl fade-in">
          <label htmlFor="opacity" className="text-[11px] text-ink-2">
            Opacity
          </label>
          <input
            id="opacity"
            type="range"
            min={35}
            max={100}
            value={Math.round(prefs.opacity * 100)}
            onChange={(e) => onPrefs({ opacity: Number(e.target.value) / 100 })}
            className="w-28 accent-[#338ced]"
          />
          <span className="tabular w-8 text-right text-[11px] text-ink-2">{Math.round(prefs.opacity * 100)}%</span>
        </div>
      )}
    </div>
  );
}
