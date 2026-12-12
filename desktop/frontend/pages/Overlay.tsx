/** The floating overlay: title bar, five analysis tabs, compact mode and modals. */
import { AlertCircle, BarChart3, Columns3, Crosshair, Layers, Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";

import { ConfirmRecognition } from "../components/ConfirmRecognition";
import { Modal } from "../components/Modal";
import { PositionEditor } from "../components/PositionEditor";
import { TitleBar } from "../components/TitleBar";
import { Button, cx } from "../components/ui";
import { useApp } from "../hooks/useApp";
import { usePrefs } from "../hooks/usePrefs";
import { bridge } from "../services/bridge";
import { BreakdownTab } from "./tabs/BreakdownTab";
import { CompareTab } from "./tabs/CompareTab";
import { LiveTab } from "./tabs/LiveTab";
import { ReviewTab } from "./tabs/ReviewTab";
import { StatsTab } from "./tabs/StatsTab";
import { SetupWizard } from "./SetupWizard";

const TABS = [
  { id: "live", label: "Live", icon: Crosshair },
  { id: "breakdown", label: "Breakdown", icon: Layers },
  { id: "compare", label: "Compare", icon: Columns3 },
  { id: "review", label: "Review", icon: BarChart3 },
  { id: "stats", label: "Stats", icon: BarChart3 },
] as const;
type TabId = (typeof TABS)[number]["id"];

function CompactView() {
  const { analysis, locked, blocked, analyzing, progress, watch, captureOnce, startWatch, stopWatch } = useApp();
  const best = analysis?.engine.best_move;
  return (
    <div className="flex h-full items-center gap-3 px-3" data-testid="compact">
      {locked || blocked ? (
        <div className="flex min-w-0 flex-1 items-center gap-2 text-[12px] text-ink-2">
          <AlertCircle size={16} className="shrink-0 text-bad" aria-hidden />
          <span className="truncate">{locked ? "Live game detected: suggestions are off." : blocked?.message}</span>
        </div>
      ) : best ? (
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span className="text-[22px] font-semibold leading-none">{best.san}</span>
            <span className="tabular text-[13px] text-ink-2">{analysis!.engine.evaluation.text}</span>
          </div>
          <div className="truncate text-[11px] text-ink-3">
            {best.pv_san.slice(1, 6).join(" ")} · depth {analysis!.engine.depth}
          </div>
        </div>
      ) : (
        <div className="flex-1 text-[12px] text-ink-2">{analyzing ? `Analyzing… depth ${progress?.depth ?? 0}` : "No position analyzed yet."}</div>
      )}
      <div className="flex flex-col gap-1">
        <Button size="sm" variant="ghost" onClick={() => void captureOnce()} disabled={watch?.running}>
          Capture
        </Button>
        <Button size="sm" variant={watch?.running ? "primary" : "ghost"} onClick={() => void (watch?.running ? stopWatch() : startWatch())}>
          {watch?.running ? "Watching" : "Watch"}
        </Button>
      </div>
    </div>
  );
}

export function Overlay() {
  const app = useApp();
  const { prefs, update } = usePrefs();
  const [tab, setTab] = useState<TabId>("live");
  const [editing, setEditing] = useState(false);
  const [skipWizard, setSkipWizard] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.altKey) return;
      const i = Number(e.key) - 1;
      if (i >= 0 && i < TABS.length) {
        setTab(TABS[i].id);
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const compact = !!prefs?.compact;
  const needsWizard = !!app.settings && !app.settings.setup_complete && !skipWizard;
  const backendDown = app.backend && app.backend.state !== "ready";

  return (
    <div className="flex h-screen flex-col overflow-hidden rounded-[10px] border border-line-2 bg-base/95 text-ink shadow-2xl">
      <TitleBar
        connected={app.connected}
        status={app.status}
        prefs={prefs}
        onPrefs={(p) => void update(p)}
        onSettings={() => void bridge.openSettings()}
        onMinimize={() => void bridge.minimize()}
        onHide={() => void bridge.hideOverlay()}
        onClose={() => void bridge.close()}
      />
      {backendDown && (
        <div className="flex items-center gap-2 border-b border-line bg-panel px-3 py-1.5 text-[11.5px] text-ink-2" role="status">
          {app.backend!.state === "failed" ? <AlertCircle size={13} className="text-bad" aria-hidden /> : <Loader2 size={13} className="animate-spin" aria-hidden />}
          <span className="flex-1">{app.backend!.state === "failed" ? app.backend!.message ?? "The analysis service stopped." : "Starting the analysis service…"}</span>
          {app.backend!.state === "failed" && (
            <Button size="sm" onClick={() => void bridge.restartBackend()}>
              Restart
            </Button>
          )}
        </div>
      )}
      {compact ? (
        <CompactView />
      ) : needsWizard ? (
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
          <SetupWizard onDone={() => setSkipWizard(true)} />
        </div>
      ) : (
        <>
          <nav className="flex shrink-0 gap-0.5 border-b border-line px-1.5" role="tablist" aria-label="Views">
            {TABS.map((t, i) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={tab === t.id}
                title={`${t.label} (Alt+${i + 1})`}
                onClick={() => setTab(t.id)}
                className={cx("relative px-2.5 py-2 text-[12px] transition-colors", tab === t.id ? "text-ink" : "text-ink-3 hover:text-ink-2")}
              >
                {t.label}
                {tab === t.id && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded bg-series" />}
              </button>
            ))}
          </nav>
          <main className="min-h-0 flex-1 overflow-y-auto px-3 py-3" role="tabpanel">
            {tab === "live" && <LiveTab onEdit={() => setEditing(true)} />}
            {tab === "breakdown" && <BreakdownTab />}
            {tab === "compare" && <CompareTab />}
            {tab === "review" && <ReviewTab />}
            {tab === "stats" && <StatsTab />}
          </main>
        </>
      )}
      {app.error && !compact && (
        <div className="flex items-start gap-2 border-t border-bad/30 bg-bad-fill/12 px-3 py-2 text-[12px] text-ink fade-in" role="alert">
          <AlertCircle size={14} className="mt-0.5 shrink-0 text-bad" aria-hidden />
          <span className="flex-1">{app.error}</span>
          <button type="button" aria-label="Dismiss" onClick={app.clearError} className="text-ink-3 hover:text-ink">
            <X size={14} />
          </button>
        </div>
      )}
      {editing && (
        <Modal title="Set up a position" onClose={() => setEditing(false)} wide>
          <PositionEditor
            api={app.api}
            initialFen={app.position?.fen}
            onCancel={() => setEditing(false)}
            onConfirm={(fen) => {
              setEditing(false);
              setTab("live");
              void app.analyzePosition(fen, "manual");
            }}
          />
        </Modal>
      )}
      {app.pendingConfirm && <ConfirmRecognition pending={app.pendingConfirm} api={app.api} onConfirm={(f) => void app.confirmRecognition(f)} onCancel={app.dismissConfirm} />}
    </div>
  );
}
