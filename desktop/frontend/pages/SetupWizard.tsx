/** First-launch setup: fair-play policy, engine check, Claude key or demo mode, preset, appearance, recognition test, sample analysis. */
import { Check, ChevronLeft, ChevronRight, Cpu, KeyRound, ScanLine, ShieldCheck, SlidersHorizontal, Sparkles, SunDim } from "lucide-react";
import { ReactNode, useEffect, useState } from "react";

import { Board } from "../components/Board";
import { Badge, Button, cx, inputCls, Spinner, Toggle } from "../components/ui";
import { useApp } from "../hooks/useApp";
import { usePrefs } from "../hooks/usePrefs";
import { bridge } from "../services/bridge";
import type { Analysis, CredentialStatus, Recognition } from "../services/types";

const SAMPLE_FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4";

function Step({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="space-y-3 fade-in">
      <div className="flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-md bg-series/15 text-series">{icon}</span>
        <h2 className="text-[15px] font-semibold">{title}</h2>
      </div>
      <div className="space-y-2.5 text-[12.5px] leading-relaxed text-ink-2">{children}</div>
    </div>
  );
}

export function SetupWizard({ onDone }: { onDone: () => void }) {
  const app = useApp();
  const { prefs, update } = usePrefs();
  const [step, setStep] = useState(0);
  const [agreed, setAgreed] = useState(false);
  const [cred, setCred] = useState<CredentialStatus | null>(null);
  const [key, setKey] = useState("");
  const [keyMsg, setKeyMsg] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const [rec, setRec] = useState<{ rec: Recognition; expected: string; image: string } | null>(null);
  const [sample, setSample] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void bridge.credentialStatus().then(setCred).catch(() => undefined);
  }, []);

  const saveKey = async () => {
    setKeyMsg(null);
    try {
      const s = await bridge.setApiKey(key.trim());
      setCred(s);
      setKey("");
      setKeyMsg("Saved in secure storage.");
      await app.refreshStatus();
    } catch (e) {
      setKeyMsg(e instanceof Error ? e.message.replace(/^Error invoking remote method '[^']+': (Error: )?/, "") : String(e));
    }
  };

  const testKey = async () => {
    if (!app.api) return;
    setTesting(true);
    try {
      const r = await app.api.testClaude();
      setKeyMsg(r.ok ? `Connected to Claude (${r.model}).` : r.message ?? "Claude could not be reached.");
    } finally {
      setTesting(false);
    }
  };

  const testRecognition = async () => {
    if (!app.api) return;
    setBusy(true);
    try {
      const s = await app.api.sampleBoard("green");
      const r = await app.api.recognizeImage(s.image);
      setRec({ rec: r.recognition, expected: s.fen, image: s.image });
    } finally {
      setBusy(false);
    }
  };

  const runSample = async () => {
    if (!app.api) return;
    setBusy(true);
    try {
      setSample(await app.api.analyze({ fen: SAMPLE_FEN, source: "demo", preset: "quick" }));
    } catch (e) {
      app.reportError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const finish = async () => {
    await app.updateSettings({ setup_complete: true });
    onDone();
  };

  const engine = app.status?.engine;
  const steps: { title: string; body: ReactNode; canNext: boolean }[] = [
    {
      title: "Fair play first",
      canNext: agreed,
      body: (
        <Step icon={<ShieldCheck size={16} />} title="Fair play first">
          <p>ChessVision helps you study. It gives engine suggestions only for analysis boards, finished games, imported PGN, offline practice and positions you enter yourself.</p>
          <ul className="list-disc space-y-1 pl-4">
            <li>During a live online game, rated or casual, suggestions are switched off. If ChessVision cannot tell whether a game is live, it treats it as live.</li>
            <li>It never moves pieces, clicks the board, injects scripts into websites or reads your accounts.</li>
            <li>Using engine help in a live game breaks the rules of every chess site.</li>
          </ul>
          <label className="flex items-center gap-2 text-ink">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="accent-[#338ced]" />I will use ChessVision only for study and analysis.
          </label>
        </Step>
      ),
    },
    {
      title: "Engine",
      canNext: true,
      body: (
        <Step icon={<Cpu size={16} />} title="Stockfish engine">
          {engine?.running ? (
            <p className="flex items-center gap-1.5 text-good">
              <Check size={14} aria-hidden /> {engine.name} is running.
            </p>
          ) : (
            <>
              <p className="text-bad">{engine?.error ?? "The engine is not running yet."}</p>
              <p>Stockfish ships with the app. If you removed it, set its path in Settings → Engine.</p>
              <Button size="sm" onClick={() => void app.api?.restartEngine().then(app.refreshStatus)}>
                Try again
              </Button>
            </>
          )}
          <p className="text-[11px] text-ink-3">Stockfish is free software under the GNU GPL v3. Its license and source link are in Settings → About.</p>
        </Step>
      ),
    },
    {
      title: "Claude",
      canNext: true,
      body: (
        <Step icon={<KeyRound size={16} />} title="Claude explanations (optional)">
          <p>Claude turns Stockfish's lines into plain-language explanations. Without a key, everything else works and explanations use an offline summary of the engine output.</p>
          {cred?.hasKey ? (
            <p className="flex items-center gap-1.5 text-good">
              <Check size={14} aria-hidden /> A key is configured ({cred.source === "environment" ? "from ANTHROPIC_API_KEY" : "in secure storage"}).
            </p>
          ) : (
            <div className="flex gap-1.5">
              <input type="password" autoComplete="off" aria-label="Anthropic API key" placeholder="sk-ant-…" value={key} onChange={(e) => setKey(e.target.value)} className={cx(inputCls, "min-w-0 flex-1")} />
              <Button size="sm" variant="primary" disabled={!key.trim()} onClick={() => void saveKey()}>
                Save
              </Button>
            </div>
          )}
          {cred?.hasKey && (
            <Button size="sm" onClick={() => void testKey()} disabled={testing}>
              {testing ? <Spinner /> : null} Test connection
            </Button>
          )}
          {keyMsg && <p className="text-[11.5px] text-ink">{keyMsg}</p>}
          <p className="text-[11px] text-ink-3">
            The key is encrypted with your Windows account and never reaches the window's code. Get one at{" "}
            <button type="button" className="underline" onClick={() => void bridge.openExternal("https://console.anthropic.com/")}>
              console.anthropic.com
            </button>
            , or skip this step to use demo mode.
          </p>
        </Step>
      ),
    },
    {
      title: "Preset",
      canNext: true,
      body: (
        <Step icon={<SlidersHorizontal size={16} />} title="Analysis depth">
          <div className="grid grid-cols-3 gap-1.5">
            {(["quick", "balanced", "deep"] as const).map((p) => {
              const ps = app.settings?.presets[p];
              return (
                <button
                  key={p}
                  type="button"
                  aria-pressed={app.settings?.preset === p}
                  onClick={() => void app.updateSettings({ preset: p })}
                  className={cx("rounded-md border px-2 py-2 text-left", app.settings?.preset === p ? "border-series bg-series/15 text-ink" : "border-line hover:bg-white/5")}
                >
                  <div className="text-[12.5px] font-semibold capitalize text-ink">{p}</div>
                  {ps && <div className="tabular text-[11px]">depth {ps.depth} · {ps.time_ms / 1000}s</div>}
                </button>
              );
            })}
          </div>
          <p>Quick suits the live overlay; Deep is better for hard middlegames and endgames. You can switch per position.</p>
        </Step>
      ),
    },
    {
      title: "Appearance",
      canNext: true,
      body: (
        <Step icon={<SunDim size={16} />} title="Overlay appearance">
          {prefs && (
            <>
              <label className="flex items-center gap-3">
                <span className="w-24">Opacity</span>
                <input type="range" min={35} max={100} value={Math.round(prefs.opacity * 100)} onChange={(e) => void update({ opacity: Number(e.target.value) / 100 })} className="flex-1 accent-[#338ced]" aria-label="Opacity" />
                <span className="tabular w-9 text-right">{Math.round(prefs.opacity * 100)}%</span>
              </label>
              <div className="flex items-center justify-between">
                <span>Keep on top of other windows</span>
                <Toggle checked={prefs.alwaysOnTop} onChange={(v) => void update({ alwaysOnTop: v })} label="Keep on top" />
              </div>
              <div className="flex items-center justify-between">
                <span>Hide the overlay from screen capture and sharing</span>
                <Toggle checked={prefs.contentProtection} onChange={(v) => void update({ contentProtection: v })} label="Hide from screen capture" />
              </div>
              <p className="text-[11px] text-ink-3">
                Show or hide the overlay with <kbd className="rounded border border-line px-1">{prefs.toggleShortcut}</kbd>. Drag the title bar to move it; drag an edge to resize.
              </p>
            </>
          )}
        </Step>
      ),
    },
    {
      title: "Recognition",
      canNext: true,
      body: (
        <Step icon={<ScanLine size={16} />} title="Test board recognition">
          <p>This reads a generated board image the same way a screen capture is read.</p>
          <Button size="sm" onClick={() => void testRecognition()} disabled={busy}>
            {busy ? <Spinner /> : null} Run test
          </Button>
          {rec && (
            <div className="flex gap-2.5">
              <img src={rec.image} alt="Test board" className="w-28 rounded" />
              <div className="space-y-1 text-[12px]">
                {rec.rec.board_fen === rec.expected.split(" ")[0] ? (
                  <p className="flex items-center gap-1.5 text-good">
                    <Check size={14} aria-hidden /> Read correctly
                  </p>
                ) : (
                  <p className="text-warn">Some squares were read differently. Calibrate for your board theme in Settings → Capture.</p>
                )}
                <Badge>confidence {Math.round(rec.rec.confidence * 100)}%</Badge>
                <div className="tabular text-[11px] text-ink-3">{rec.rec.timing_ms.toFixed(0)} ms</div>
              </div>
            </div>
          )}
          <p className="text-[11px] text-ink-3">For best results with your own board, use Settings → Capture → Calibrate while the starting position is on screen.</p>
        </Step>
      ),
    },
    {
      title: "Try it",
      canNext: true,
      body: (
        <Step icon={<Sparkles size={16} />} title="Sample analysis">
          <p>Analyze a practice position: White's queen and bishop are both aiming at f7.</p>
          <Button size="sm" variant="primary" onClick={() => void runSample()} disabled={busy || !engine?.running}>
            {busy ? <Spinner /> : null} Analyze sample
          </Button>
          {sample?.engine.best_move && (
            <div className="flex gap-2.5">
              <Board fen={SAMPLE_FEN} className="w-32 rounded" label="Sample position" />
              <div className="space-y-1 text-[12px]">
                <div>
                  Best move <span className="text-[16px] font-semibold text-ink">{sample.engine.best_move.san}</span> <span className="tabular">{sample.engine.evaluation.text}</span>
                </div>
                <div className="text-[11px] text-ink-3">{sample.engine.best_move.pv_san.slice(0, 5).join(" ")}</div>
                <div className="text-[11px] text-ink-3">depth {sample.engine.depth}</div>
              </div>
            </div>
          )}
        </Step>
      ),
    },
  ];
  const s = steps[step];
  const last = step === steps.length - 1;
  return (
    <div className="flex h-full flex-col" data-testid="setup-wizard">
      <div className="mb-3 flex gap-1" aria-label={`Step ${step + 1} of ${steps.length}`}>
        {steps.map((x, i) => (
          <span key={x.title} className={cx("h-1 flex-1 rounded", i <= step ? "bg-series" : "bg-white/8")} />
        ))}
      </div>
      <div className="flex-1">{s.body}</div>
      <div className="mt-4 flex items-center justify-between">
        <Button variant="ghost" size="sm" onClick={() => setStep(step - 1)} disabled={step === 0}>
          <ChevronLeft size={13} aria-hidden /> Back
        </Button>
        <span className="text-[11px] text-ink-3">
          {step + 1} / {steps.length}
        </span>
        {last ? (
          <Button variant="primary" size="sm" onClick={() => void finish()}>
            Finish <Check size={13} aria-hidden />
          </Button>
        ) : (
          <Button variant="primary" size="sm" onClick={() => setStep(step + 1)} disabled={!s.canNext}>
            Next <ChevronRight size={13} aria-hidden />
          </Button>
        )}
      </div>
    </div>
  );
}
