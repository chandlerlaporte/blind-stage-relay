/** Settings window: engine, Claude, capture & recognition, overlay, fair play, data and licenses. */
import { Bot, Cpu, Database, Info, Monitor, ScanLine, ShieldCheck } from "lucide-react";
import { ReactNode, useCallback, useEffect, useState } from "react";

import { Badge, Button, cx, Field, inputCls, Spinner, Toggle } from "../components/ui";
import { useApp } from "../hooks/useApp";
import { usePrefs } from "../hooks/usePrefs";
import { bridge } from "../services/bridge";
import type { CredentialStatus, Settings as S, VisionProfile } from "../services/types";

const SECTIONS = [
  { id: "engine", label: "Engine", icon: Cpu },
  { id: "claude", label: "Claude", icon: Bot },
  { id: "capture", label: "Capture", icon: ScanLine },
  { id: "overlay", label: "Overlay", icon: Monitor },
  { id: "safety", label: "Fair play", icon: ShieldCheck },
  { id: "data", label: "Data", icon: Database },
  { id: "about", label: "About", icon: Info },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

function errText(e: unknown): string {
  return e instanceof Error ? e.message.replace(/^Error invoking remote method '[^']+': (Error: )?/, "") : String(e);
}

function Num({ value, min, max, step = 1, onCommit, label, suffix }: { value: number; min: number; max: number; step?: number; onCommit: (v: number) => void; label: string; suffix?: string }) {
  const [v, setV] = useState(String(value));
  useEffect(() => setV(String(value)), [value]);
  const commit = () => {
    const n = Number(v);
    if (!Number.isFinite(n)) return setV(String(value));
    const c = Math.min(max, Math.max(min, n));
    setV(String(c));
    if (c !== value) onCommit(c);
  };
  return (
    <span className="inline-flex items-center gap-1.5">
      <input type="number" aria-label={label} className={cx(inputCls, "w-24 tabular")} min={min} max={max} step={step} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
      {suffix && <span className="text-[11.5px] text-ink-3">{suffix}</span>}
    </span>
  );
}

function Row({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line py-2.5 last:border-b-0">
      <div className="min-w-0">
        <div className="text-[13px] text-ink">{label}</div>
        {hint && <div className="text-[11.5px] leading-snug text-ink-3">{hint}</div>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function H({ children }: { children: ReactNode }) {
  return <h2 className="mb-1 mt-4 text-[11px] font-semibold uppercase tracking-wider text-ink-3 first:mt-0">{children}</h2>;
}

function EngineSection({ s, set }: { s: S; set: (p: Partial<S>) => void }) {
  const { status, api, refreshStatus } = useApp();
  const [path, setPath] = useState(s.stockfish_path ?? "");
  const [busy, setBusy] = useState(false);
  const e = status?.engine;
  return (
    <>
      <H>Stockfish</H>
      <Row label={!e ? "Checking…" : e.running ? e.name ?? "Running" : "Not running"} hint={e?.error ?? e?.path ?? undefined}>
        <Button
          size="sm"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            await api?.restartEngine().catch(() => undefined);
            await refreshStatus();
            setBusy(false);
          }}
        >
          {busy ? <Spinner /> : null} Restart engine
        </Button>
      </Row>
      <Field label="Custom engine path" hint="Leave empty to use the bundled Stockfish. Must be a UCI engine executable.">
        <div className="flex gap-1.5">
          <input className={cx(inputCls, "flex-1 font-mono text-[12px]")} value={path} onChange={(ev) => setPath(ev.target.value)} placeholder={"C:\\Tools\\stockfish.exe"} maxLength={1024} spellCheck={false} />
          <Button size="sm" onClick={() => set({ stockfish_path: path.trim() || null })}>
            Apply
          </Button>
        </div>
      </Field>
      <H>Analysis</H>
      <Row label="Default preset">
        <select className={inputCls} value={s.preset} onChange={(ev) => set({ preset: ev.target.value as S["preset"] })} aria-label="Default preset">
          <option value="quick">Quick</option>
          <option value="balanced">Balanced</option>
          <option value="deep">Deep</option>
        </select>
      </Row>
      {(["quick", "balanced", "deep"] as const).map((p) => (
        <Row key={p} label={`${p[0].toUpperCase()}${p.slice(1)} preset`} hint="Search stops at whichever limit is reached first.">
          <span className="flex gap-2">
            <Num label={`${p} depth`} value={s.presets[p].depth} min={4} max={40} suffix="depth" onCommit={(v) => set({ presets: { ...s.presets, [p]: { ...s.presets[p], depth: v } } })} />
            <Num label={`${p} time`} value={s.presets[p].time_ms} min={100} max={120000} step={100} suffix="ms" onCommit={(v) => set({ presets: { ...s.presets, [p]: { ...s.presets[p], time_ms: v } } })} />
          </span>
        </Row>
      ))}
      <Row label="Lines (Multi-PV)" hint="How many candidate moves to show.">
        <Num label="Multi-PV" value={s.multipv} min={1} max={5} onCommit={(v) => set({ multipv: v })} />
      </Row>
      <Row label="Threads">
        <Num label="Threads" value={s.engine_threads} min={1} max={64} onCommit={(v) => set({ engine_threads: v })} />
      </Row>
      <Row label="Hash">
        <Num label="Hash" value={s.engine_hash_mb} min={16} max={4096} step={16} suffix="MB" onCommit={(v) => set({ engine_hash_mb: v })} />
      </Row>
      <Row label="Detect opponent threats" hint="Runs one extra short search to see what the opponent would do if it were their move.">
        <Toggle checked={s.detect_threats} onChange={(v) => set({ detect_threats: v })} label="Detect threats" />
      </Row>
      <H>Game review</H>
      <Row label="Depth and time per move">
        <span className="flex gap-2">
          <Num label="Review depth" value={s.review_depth} min={6} max={30} suffix="depth" onCommit={(v) => set({ review_depth: v })} />
          <Num label="Review time" value={s.review_time_ms} min={100} max={30000} step={100} suffix="ms" onCommit={(v) => set({ review_time_ms: v })} />
        </span>
      </Row>
    </>
  );
}

function ClaudeSection({ s, set }: { s: S; set: (p: Partial<S>) => void }) {
  const { api, status, refreshStatus } = useApp();
  const [cred, setCred] = useState<CredentialStatus | null>(null);
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => void bridge.credentialStatus().then(setCred).catch(() => undefined), []);
  return (
    <>
      <H>API key</H>
      <Row
        label={cred?.hasKey ? "Key configured" : "No key"}
        hint={cred?.hasKey ? (cred.source === "environment" ? "Read from the ANTHROPIC_API_KEY environment variable." : "Stored encrypted with your Windows account (DPAPI).") : "Without a key, explanations use an offline summary of the engine output."}
      >
        {cred?.source === "secure_storage" && (
          <Button size="sm" variant="danger" onClick={async () => setCred(await bridge.clearApiKey())}>
            Remove key
          </Button>
        )}
      </Row>
      <Field label="New key" hint={cred && !cred.encryptionAvailable ? "Secure storage is not available on this system; set ANTHROPIC_API_KEY instead." : "The key is never shown again and never sent to the window's code."}>
        <div className="flex gap-1.5">
          <input type="password" autoComplete="off" className={cx(inputCls, "flex-1")} value={key} onChange={(e) => setKey(e.target.value)} placeholder="sk-ant-…" aria-label="API key" disabled={cred ? !cred.encryptionAvailable : false} />
          <Button
            size="sm"
            variant="primary"
            disabled={!key.trim()}
            onClick={async () => {
              try {
                setCred(await bridge.setApiKey(key.trim()));
                setKey("");
                setMsg({ ok: true, text: "Saved." });
                await refreshStatus();
              } catch (e) {
                setMsg({ ok: false, text: errText(e) });
              }
            }}
          >
            Save
          </Button>
          <Button
            size="sm"
            disabled={busy || !cred?.hasKey}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await api!.testClaude();
                setMsg({ ok: r.ok, text: r.ok ? `Connected (${r.model}).` : r.message ?? "Failed." });
              } catch (e) {
                setMsg({ ok: false, text: errText(e) });
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? <Spinner /> : null} Test
          </Button>
        </div>
      </Field>
      {msg && <div className={cx("text-[12px]", msg.ok ? "text-good" : "text-bad")}>{msg.text}</div>}
      <div className="text-[11.5px] text-ink-3">
        Status: {status?.ai.available ? "available" : status?.ai.message ?? status?.ai.reason ?? "unknown"}.{" "}
        <button type="button" className="underline" onClick={() => void bridge.openExternal("https://console.anthropic.com/")}>
          Get a key
        </button>
      </div>
      <H>Behavior</H>
      <Row label="Use Claude for explanations">
        <Toggle checked={s.claude_enabled} onChange={(v) => set({ claude_enabled: v })} label="Use Claude" />
      </Row>
      <Row label="Explain automatically" hint="Ask Claude after each new analysis. Results are cached, so an unchanged position is never sent twice.">
        <Toggle checked={s.claude_auto_explain} onChange={(v) => set({ claude_auto_explain: v })} label="Explain automatically" />
      </Row>
      <Row label="Model">
        <input className={cx(inputCls, "w-48 font-mono text-[12px]")} defaultValue={s.claude_model} maxLength={80} onBlur={(e) => e.target.value.trim() && e.target.value !== s.claude_model && set({ claude_model: e.target.value.trim() })} aria-label="Model" />
      </Row>
      <Row label="Effort" hint="Higher effort gives more thorough explanations but takes longer.">
        <select className={inputCls} value={s.claude_effort} onChange={(e) => set({ claude_effort: e.target.value as S["claude_effort"] })} aria-label="Effort">
          {["low", "medium", "high", "xhigh", "max"].map((x) => (
            <option key={x} value={x}>
              {x}
            </option>
          ))}
        </select>
      </Row>
    </>
  );
}

function CaptureSection({ s, set }: { s: S; set: (p: Partial<S>) => void }) {
  const { api } = useApp();
  const { prefs } = usePrefs();
  const [profiles, setProfiles] = useState<VisionProfile[]>([]);
  const [active, setActive] = useState<number | null>(null);
  const [name, setName] = useState("My board");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    if (!api) return;
    const r = await api.profiles();
    setProfiles(r.profiles);
    setActive(r.active_profile_id);
  }, [api]);
  useEffect(() => void load(), [load]);

  const calibrate = async () => {
    if (!api) return;
    const region = prefs?.lastRegion ?? (await bridge.selectRegion());
    if (!region) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.calibrate({ name: name.trim() || "My board", region, orientation: s.orientation_mode });
      setMsg({ ok: r.self_check, text: r.self_check ? `Calibrated "${r.name}" with ${r.templates} piece templates${r.flipped ? " (Black at the bottom)" : ""}.` : "Calibration finished, but the self-check did not read the start position back correctly." });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <H>Screen region</H>
      <Row label={prefs?.lastRegion ? `${prefs.lastRegion.width} × ${prefs.lastRegion.height} at ${prefs.lastRegion.left}, ${prefs.lastRegion.top}` : "No region selected"} hint="The area of the screen that contains the board.">
        <Button size="sm" onClick={() => void bridge.selectRegion()}>
          Select region
        </Button>
      </Row>
      <H>Live watch</H>
      <Row label="Capture interval" hint="How often the region is checked for a change.">
        <Num label="Capture interval" value={s.capture_interval_ms} min={150} max={5000} step={50} suffix="ms" onCommit={(v) => set({ capture_interval_ms: v })} />
      </Row>
      <Row label="Stable frames" hint="Frames the board must stay still before it is read (ignores animations).">
        <Num label="Stable frames" value={s.capture_stable_frames} min={1} max={10} onCommit={(v) => set({ capture_stable_frames: v })} />
      </Row>
      <Row label="Analyze automatically">
        <Toggle checked={s.auto_analyze} onChange={(v) => set({ auto_analyze: v })} label="Analyze automatically" />
      </Row>
      <Row label="Debounce" hint="Wait this long after a change before starting the engine.">
        <Num label="Debounce" value={s.analysis_debounce_ms} min={0} max={5000} step={50} suffix="ms" onCommit={(v) => set({ analysis_debounce_ms: v })} />
      </Row>
      <H>Recognition</H>
      <Row label="Board orientation">
        <select className={inputCls} value={s.orientation_mode} onChange={(e) => set({ orientation_mode: e.target.value as S["orientation_mode"] })} aria-label="Orientation">
          <option value="auto">Detect automatically</option>
          <option value="white">White at the bottom</option>
          <option value="black">Black at the bottom</option>
        </select>
      </Row>
      <Row label="Ask me to confirm below" hint="Positions read with lower confidence open the editor first.">
        <Num label="Confidence threshold" value={Math.round(s.confidence_threshold * 100)} min={30} max={99} suffix="%" onCommit={(v) => set({ confidence_threshold: v / 100 })} />
      </Row>
      <H>Calibration</H>
      <p className="mb-2 text-[12px] text-ink-2">Set up the starting position on your board (an analysis board works), select its region, then calibrate. This teaches the app your piece set and colors.</p>
      <div className="flex gap-1.5">
        <input className={cx(inputCls, "flex-1")} value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="Profile name" />
        <Button size="sm" variant="primary" onClick={() => void calibrate()} disabled={busy}>
          {busy ? <Spinner /> : null} Calibrate
        </Button>
      </div>
      {msg && <div className={cx("mt-1.5 text-[12px]", msg.ok ? "text-good" : "text-warn")}>{msg.text}</div>}
      <ul className="mt-2 divide-y divide-line rounded-md border border-line">
        <li className="flex items-center justify-between px-2.5 py-1.5 text-[12.5px]">
          <span>Built-in templates (common themes)</span>
          {active === null ? <Badge tone="good">active</Badge> : <Button size="sm" variant="ghost" onClick={async () => { await api?.deactivateProfile(); await load(); }}>Use</Button>}
        </li>
        {profiles.map((p) => (
          <li key={p.id} className="flex items-center justify-between gap-2 px-2.5 py-1.5 text-[12.5px]">
            <span className="flex-1 truncate">{p.name} <span className="text-ink-3">· {p.created_at}</span></span>
            {active === p.id ? <Badge tone="good">active</Badge> : <Button size="sm" variant="ghost" onClick={async () => { await api?.activateProfile(p.id); await load(); }}>Use</Button>}
            <Button size="sm" variant="ghost" onClick={async () => { await api?.deleteProfile(p.id); await load(); }}>Delete</Button>
          </li>
        ))}
      </ul>
    </>
  );
}

function OverlaySection() {
  const { prefs, update } = usePrefs();
  const [shortcut, setShortcut] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    if (prefs) setShortcut(prefs.toggleShortcut);
  }, [prefs?.toggleShortcut]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!prefs) return <Spinner />;
  return (
    <>
      <H>Window</H>
      <Row label="Opacity">
        <span className="flex items-center gap-2">
          <input type="range" min={35} max={100} value={Math.round(prefs.opacity * 100)} onChange={(e) => void update({ opacity: Number(e.target.value) / 100 })} className="w-40 accent-[#338ced]" aria-label="Opacity" />
          <span className="tabular w-9 text-right text-[12px]">{Math.round(prefs.opacity * 100)}%</span>
        </span>
      </Row>
      <Row label="Always on top">
        <Toggle checked={prefs.alwaysOnTop} onChange={(v) => void update({ alwaysOnTop: v })} label="Always on top" />
      </Row>
      <Row label="Compact mode" hint="Shows only the best move and evaluation.">
        <Toggle checked={prefs.compact} onChange={(v) => void update({ compact: v })} label="Compact mode" />
      </Row>
      <Row label="Hide from screen capture" hint="Keeps the overlay out of screenshots, recordings and screen sharing, and out of its own board captures.">
        <Toggle checked={prefs.contentProtection} onChange={(v) => void update({ contentProtection: v })} label="Hide from screen capture" />
      </Row>
      <Row label="Show / hide shortcut" hint="For example CommandOrControl+Shift+Space.">
        <span className="flex gap-1.5">
          <input className={cx(inputCls, "w-52 font-mono text-[12px]")} value={shortcut} onChange={(e) => setShortcut(e.target.value)} maxLength={60} aria-label="Shortcut" />
          <Button
            size="sm"
            onClick={async () => {
              try {
                await bridge.setPrefs({ toggleShortcut: shortcut.trim() });
                setMsg("Shortcut updated.");
              } catch (e) {
                setMsg(errText(e));
              }
            }}
          >
            Apply
          </Button>
        </span>
      </Row>
      {msg && <div className="text-[12px] text-ink-2">{msg}</div>}
    </>
  );
}

function SafetySection({ s, set }: { s: S; set: (p: Partial<S>) => void }) {
  const { api, status } = useApp();
  const [events, setEvents] = useState<{ created_at: string; decision: string; reason_code: string; source: string; detail: string | null }[]>([]);
  const [kw, setKw] = useState(s.safety_extra_blocked_keywords.join(", "));
  const [names, setNames] = useState(s.player_names.join(", "));
  useEffect(() => void api?.safetyEvents(30).then((r) => setEvents(r.events)).catch(() => undefined), [api]);
  const g = status?.safety.guardian;
  const split = (x: string) => x.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 50);
  return (
    <>
      <H>Policy</H>
      <p className="text-[12.5px] leading-relaxed text-ink-2">{status?.safety.policy}</p>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-[12px] text-ink-2">
        <li>Suggestions are off during live online games, rated or casual. Unknown screen contexts are treated as live.</li>
        <li>After a live game is seen, suggestions stay off for every source for two minutes.</li>
        <li>ChessVision never moves pieces, clicks the board, injects scripts, or stores site passwords or cookies.</li>
      </ul>
      <H>Status</H>
      <Row label={status?.safety.locked ? "Suggestions paused: live game detected" : "No live game detected"} hint={status?.safety.locked ? `${Math.ceil(status.safety.lockout_remaining_s)} s remaining` : undefined}>
        <Badge tone={status?.safety.locked ? "bad" : "good"}>{status?.safety.locked ? "locked" : "clear"}</Badge>
      </Row>
      <Row label="Window guardian" hint={g?.available ? `Scans open windows for live games every 2 s. Last scan saw ${g.windows_scanned} windows.` : "Window scanning is only available on Windows."}>
        <Badge tone={g?.running ? "good" : "neutral"}>{g?.running ? "running" : "off"}</Badge>
      </Row>
      <Field label="Extra keywords that mean a live game" hint="Comma separated. Window titles containing these always block suggestions.">
        <div className="flex gap-1.5">
          <input className={cx(inputCls, "flex-1")} value={kw} onChange={(e) => setKw(e.target.value)} maxLength={2000} />
          <Button size="sm" onClick={() => set({ safety_extra_blocked_keywords: split(kw) })}>
            Save
          </Button>
        </div>
      </Field>
      <Field label="Your player names" hint="Used for statistics, so only your own moves are counted.">
        <div className="flex gap-1.5">
          <input className={cx(inputCls, "flex-1")} value={names} onChange={(e) => setNames(e.target.value)} maxLength={2000} />
          <Button size="sm" onClick={() => set({ player_names: split(names) })}>
            Save
          </Button>
        </div>
      </Field>
      <H>Recent decisions</H>
      <ul className="max-h-48 divide-y divide-line overflow-auto rounded-md border border-line text-[11.5px]">
        {events.length === 0 && <li className="px-2.5 py-1.5 text-ink-3">No events yet.</li>}
        {events.map((e, i) => (
          <li key={i} className="flex gap-2 px-2.5 py-1">
            <span className="tabular shrink-0 text-ink-3">{e.created_at}</span>
            <span className={e.decision === "blocked" ? "text-bad" : "text-ink-2"}>{e.decision}</span>
            <span className="truncate text-ink-2">{e.reason_code.replace(/_/g, " ")}{e.detail ? ` · ${e.detail}` : ""}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function DataSection() {
  const { api, status } = useApp();
  const [msg, setMsg] = useState<string | null>(null);
  const d = status?.database;
  return (
    <>
      <H>Library</H>
      {d && (
        <div className="grid grid-cols-3 gap-2 text-[12px]">
          {[
            ["Games", d.games],
            ["Positions", d.positions],
            ["Engine results", d.engine_evaluations],
            ["Explanations", d.explanations],
            ["Openings", d.openings],
          ].map(([k, v]) => (
            <div key={k as string} className="rounded-md border border-line px-2.5 py-1.5">
              <div className="text-ink-3">{k}</div>
              <div className="tabular text-[15px] font-semibold">{v}</div>
            </div>
          ))}
        </div>
      )}
      <Row label="Backups" hint={d?.last_backup_age_h != null ? `Last backup ${d.last_backup_age_h.toFixed(1)} h ago. A backup is made daily (and every 6 h while running); the last 7 are kept.` : "No backup yet."}>
        <span className="flex gap-1.5">
          <Button size="sm" onClick={async () => setMsg((await api?.backup())?.backup ? "Backup created." : "Backup failed.")}>
            Back up now
          </Button>
          <Button size="sm" variant="ghost" onClick={() => void bridge.openDataDir()}>
            Open data folder
          </Button>
        </span>
      </Row>
      {msg && <div className="text-[12px] text-ink-2">{msg}</div>}
      <p className="mt-2 text-[11.5px] text-ink-3">Everything stays on this computer. Positions are sent to Claude only when you ask for an explanation (or turn on automatic explanations).</p>
    </>
  );
}

function AboutSection() {
  const [info, setInfo] = useState<{ version: string; electron: string; platform: string } | null>(null);
  const { status } = useApp();
  useEffect(() => void bridge.appInfo().then(setInfo).catch(() => undefined), []);
  const link = (url: string, text: string) => (
    <button type="button" className="text-series underline" onClick={() => void bridge.openExternal(url)}>
      {text}
    </button>
  );
  return (
    <div className="space-y-3 text-[12.5px] leading-relaxed text-ink-2">
      <div>
        <div className="text-[15px] font-semibold text-ink">ChessVision AI {info?.version ?? status?.version}</div>
        <div className="text-[11.5px] text-ink-3">
          Electron {info?.electron} · {info?.platform} · engine {status?.engine.name ?? "not running"}
        </div>
      </div>
      <H>Third-party software</H>
      <p>
        <span className="font-semibold text-ink">Stockfish</span> is free software, distributed under the GNU General Public License version 3. ChessVision runs it as a separate program and talks to it over the UCI protocol. You can get the
        Stockfish source code from {link("https://github.com/official-stockfish/Stockfish", "github.com/official-stockfish/Stockfish")}; see {link("https://www.gnu.org/licenses/gpl-3.0.html", "the GPL v3")} and {link("https://stockfishchess.org/", "stockfishchess.org")}. The license text is included in
        {"resources\\stockfish\\COPYING.txt"} in the installation folder.
      </p>
      <p>
        Opening names and lines come from {link("https://github.com/lichess-org/chess-openings", "lichess-org/chess-openings")}, dedicated to the public domain (CC0).
      </p>
      <p>Piece glyphs use DejaVu Sans (Bitstream Vera license). Board recognition uses OpenCV (Apache 2.0); chess rules use python-chess (GPL v3).</p>
      <p>Explanations are written by Claude, made by Anthropic, from Stockfish's analysis; they can be wrong. The engine's lines are the source of truth.</p>
      <p className="text-[11.5px] text-ink-3">The full list is in THIRD_PARTY_NOTICES.md in the installation folder.</p>
    </div>
  );
}

export function Settings() {
  const { settings, updateSettings, connected, error, clearError } = useApp();
  const [section, setSection] = useState<SectionId>("engine");
  const [saveErr, setSaveErr] = useState<string | null>(null);
  useEffect(() => bridge.on("settings:section", (s) => SECTIONS.some((x) => x.id === s) && setSection(s as SectionId)), []);
  const set = async (p: Partial<S>) => {
    setSaveErr(null);
    try {
      const r = await updateSettings(p);
      if (!r) setSaveErr("The setting could not be saved.");
    } catch (e) {
      setSaveErr(errText(e));
    }
  };
  return (
    <div className="flex h-screen bg-base text-ink">
      <nav className="w-44 shrink-0 border-r border-line bg-panel px-2 py-3" aria-label="Settings sections">
        <div className="mb-3 px-2 text-[13px] font-semibold">Settings</div>
        {SECTIONS.map((s) => (
          <button
            key={s.id}
            type="button"
            aria-current={section === s.id ? "page" : undefined}
            onClick={() => setSection(s.id)}
            className={cx("flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px]", section === s.id ? "bg-white/8 text-ink" : "text-ink-2 hover:bg-white/4 hover:text-ink")}
          >
            <s.icon size={14} aria-hidden /> {s.label}
          </button>
        ))}
      </nav>
      <main className="min-w-0 flex-1 overflow-y-auto px-6 py-5">
        {(saveErr || error) && (
          <div className="mb-3 flex items-center justify-between rounded-md border border-bad/30 bg-bad-fill/10 px-3 py-1.5 text-[12px] text-bad" role="alert">
            {saveErr ?? error}
            <button type="button" className="text-ink-3" onClick={() => (setSaveErr(null), clearError())}>
              Dismiss
            </button>
          </div>
        )}
        {!connected || !settings ? (
          section === "about" ? <AboutSection /> : <div className="flex items-center gap-2 text-[13px] text-ink-2"><Spinner /> Connecting to the analysis service…</div>
        ) : (
          <>
            {section === "engine" && <EngineSection s={settings} set={set} />}
            {section === "claude" && <ClaudeSection s={settings} set={set} />}
            {section === "capture" && <CaptureSection s={settings} set={set} />}
            {section === "overlay" && <OverlaySection />}
            {section === "safety" && <SafetySection s={settings} set={set} />}
            {section === "data" && <DataSection />}
            {section === "about" && <AboutSection />}
          </>
        )}
      </main>
    </div>
  );
}
