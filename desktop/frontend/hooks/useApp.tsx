/** Application state: backend connection, current position, analysis, explanations, live watch. */
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

import { Api, ApiError, Source } from "../services/api";
import { bridge } from "../services/bridge";
import { BackendEvent, EventStream } from "../services/events";
import type {
  Analysis, BackendInfo, CaptureResult, ContextVerdict, ExplanationResult, Recognition, Region, SafetyDecision, Settings, Status, WatchState,
} from "../services/types";

export interface PositionState {
  fen: string;
  source: Source;
  historyUci: string[];
  historySan: string[];
  recognition?: Recognition | null;
}

export interface Progress { depth: number; evalText?: string; requestId?: string }

interface AppValue {
  backend: BackendInfo | null;
  api: Api | null;
  connected: boolean;
  status: Status | null;
  settings: Settings | null;
  position: PositionState | null;
  analysis: Analysis | null;
  analyzing: boolean;
  progress: Progress | null;
  blocked: SafetyDecision | null;
  error: string | null;
  explanation: ExplanationResult | null;
  explaining: boolean;
  watch: WatchState | null;
  screenContext: ContextVerdict | null;
  pendingConfirm: CaptureResult | null;
  locked: boolean;
  refreshStatus: () => Promise<void>;
  updateSettings: (patch: Partial<Settings>) => Promise<Settings | null>;
  analyzePosition: (fen: string, source: Source, opts?: { historyUci?: string[]; historySan?: string[]; recognition?: Recognition | null }) => Promise<void>;
  reanalyze: (preset?: "quick" | "balanced" | "deep") => Promise<void>;
  explain: (forceOffline?: boolean) => Promise<void>;
  captureOnce: (region?: Region | null) => Promise<void>;
  selectRegion: () => Promise<Region | null>;
  startWatch: (region?: Region | null) => Promise<void>;
  stopWatch: () => Promise<void>;
  recognizeImage: (dataUrl: string) => Promise<void>;
  confirmRecognition: (fen: string) => Promise<void>;
  dismissConfirm: () => void;
  clearError: () => void;
  reportError: (message: string) => void;
}

const Ctx = createContext<AppValue | null>(null);

export function useApp(): AppValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}

let reqCounter = 0;

export function AppProvider({ children }: { children: ReactNode }) {
  const [backend, setBackend] = useState<BackendInfo | null>(null);
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [position, setPosition] = useState<PositionState | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [blocked, setBlocked] = useState<SafetyDecision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [explanation, setExplanation] = useState<ExplanationResult | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [watch, setWatch] = useState<WatchState | null>(null);
  const [screenContext, setScreenContext] = useState<ContextVerdict | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<CaptureResult | null>(null);
  const currentReq = useRef<string | null>(null);
  const positionRef = useRef<PositionState | null>(null);
  positionRef.current = position;
  const settingsRef = useRef<Settings | null>(null);
  settingsRef.current = settings;

  const api = useMemo(() => (backend?.state === "ready" && backend.baseUrl ? new Api(backend.baseUrl, backend.token) : null), [backend?.state, backend?.baseUrl, backend?.token]);

  // Backend connection info from the main process.
  useEffect(() => {
    let alive = true;
    void bridge.backendInfo().then((b) => alive && setBackend(b));
    const off = bridge.on("backend:status", (b) => setBackend(b as BackendInfo));
    return () => {
      alive = false;
      off();
    };
  }, []);

  const refreshStatus = useCallback(async () => {
    if (!api) return;
    try {
      const s = await api.status();
      setStatus(s);
      setWatch(s.watch);
    } catch {
      /* transient */
    }
  }, [api]);

  // Initial load + periodic status refresh.
  useEffect(() => {
    if (!api) return;
    void refreshStatus();
    void api.getSettings().then(setSettings).catch(() => undefined);
    const t = setInterval(refreshStatus, 4000);
    return () => clearInterval(t);
  }, [api, refreshStatus]);

  const hideRecommendations = useCallback((decision: SafetyDecision | null) => {
    setAnalysis(null);
    setExplanation(null);
    setProgress(null);
    setBlocked(decision);
  }, []);

  const runExplain = useCallback(
    async (pos: PositionState, forceOffline = false) => {
      if (!api) return;
      setExplaining(true);
      try {
        const r = await api.explain({ fen: pos.fen, source: pos.source, history_uci: pos.historyUci, history_san: pos.historySan, force_offline: forceOffline });
        if (positionRef.current?.fen === pos.fen) {
          setExplanation(r.explanation);
          setAnalysis(r.analysis);
        }
      } catch (err) {
        if (err instanceof ApiError && err.blocked) hideRecommendations(err.detail as unknown as SafetyDecision);
        else setError(err instanceof Error ? err.message : String(err));
      } finally {
        setExplaining(false);
      }
    },
    [api, hideRecommendations],
  );

  const analyzePosition = useCallback<AppValue["analyzePosition"]>(
    async (fen, source, opts = {}) => {
      if (!api) return;
      const pos: PositionState = { fen, source, historyUci: opts.historyUci ?? [], historySan: opts.historySan ?? [], recognition: opts.recognition ?? null };
      setPosition(pos);
      setExplanation(null);
      setError(null);
      setBlocked(null);
      setAnalysis(null);
      const id = `r${++reqCounter}`;
      currentReq.current = id;
      setAnalyzing(true);
      setProgress({ depth: 0, requestId: id });
      try {
        const res = await api.analyze({ fen, source, history_uci: pos.historyUci, request_id: id });
        if (currentReq.current !== id) return;
        setAnalysis(res);
        if (settingsRef.current?.claude_auto_explain && res.engine.candidates.length) void runExplain(pos);
      } catch (err) {
        if (currentReq.current !== id) return;
        if (err instanceof ApiError && err.blocked) hideRecommendations(err.detail as unknown as SafetyDecision);
        else setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (currentReq.current === id) {
          setAnalyzing(false);
          setProgress(null);
        }
      }
    },
    [api, hideRecommendations, runExplain],
  );

  const reanalyze = useCallback(
    async (preset?: "quick" | "balanced" | "deep") => {
      const pos = positionRef.current;
      if (!api || !pos) return;
      if (preset && settingsRef.current?.preset !== preset) {
        const s = await api.patchSettings({ preset });
        setSettings(s);
      }
      await analyzePosition(pos.fen, pos.source, { historyUci: pos.historyUci, historySan: pos.historySan, recognition: pos.recognition });
    },
    [api, analyzePosition],
  );

  const explain = useCallback(async (forceOffline = false) => {
    const pos = positionRef.current;
    if (pos) await runExplain(pos, forceOffline);
  }, [runExplain]);

  const handleCapture = useCallback(
    async (res: CaptureResult) => {
      const rec = res.recognition;
      if (res.context) setScreenContext(res.context);
      if (rec.status === "no_board") {
        setError(rec.message ?? "No chessboard was found in the selected region.");
        return;
      }
      if (res.decision && !res.decision.allowed) {
        setPosition({ fen: rec.fen, source: res.source, historyUci: [], historySan: [], recognition: rec });
        hideRecommendations(res.decision);
        return;
      }
      if (rec.status !== "ok" || rec.needs_confirmation) {
        setPendingConfirm(res);
        return;
      }
      await analyzePosition(rec.fen, res.source, { recognition: rec });
    },
    [analyzePosition, hideRecommendations],
  );

  const selectRegion = useCallback(async () => {
    const r = await bridge.selectRegion();
    if (r) await bridge.setPrefs({ lastRegion: r }).catch(() => undefined);
    return r;
  }, []);

  const resolveRegion = useCallback(
    async (region?: Region | null): Promise<Region | null> => {
      if (region) return region;
      const prefs = await bridge.getPrefs();
      return prefs.lastRegion ?? (await selectRegion());
    },
    [selectRegion],
  );

  const captureOnce = useCallback(
    async (region?: Region | null) => {
      if (!api) return;
      const r = await resolveRegion(region);
      if (!r) return;
      setError(null);
      try {
        await handleCapture(await api.capture(r));
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [api, handleCapture, resolveRegion],
  );

  const startWatch = useCallback(
    async (region?: Region | null) => {
      if (!api) return;
      const r = await resolveRegion(region);
      if (!r) return;
      try {
        setWatch(await api.startWatch(r));
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [api, resolveRegion],
  );

  const stopWatch = useCallback(async () => {
    if (!api) return;
    setWatch(await api.stopWatch());
  }, [api]);

  const recognizeImage = useCallback(
    async (dataUrl: string) => {
      if (!api) return;
      setError(null);
      try {
        const res = await api.recognizeImage(dataUrl);
        if (res.recognition.status === "no_board") {
          setError(res.recognition.message ?? "No chessboard was found in the image.");
          return;
        }
        setPendingConfirm(res); // uploaded images are always confirmed by the user
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [api],
  );

  const confirmRecognition = useCallback(
    async (fen: string) => {
      const pending = pendingConfirm;
      setPendingConfirm(null);
      if (!pending) return;
      // An edited screen position no longer matches what was verified on screen.
      const unchanged = fen.split(" ")[0] === pending.recognition.board_fen;
      const source: Source = pending.source === "screen" && !unchanged ? "manual" : pending.source;
      await analyzePosition(fen, source, { recognition: pending.recognition });
    },
    [pendingConfirm, analyzePosition],
  );

  // Live events.
  useEffect(() => {
    if (!api) return;
    const stream = new EventStream(api.wsUrl);
    const offState = stream.onState(setConnected);
    const off = stream.on((ev: BackendEvent) => {
      const d = ev.data as Record<string, unknown>;
      switch (ev.type) {
        case "analysis.progress": {
          if (d.request_id && d.request_id === currentReq.current) {
            setProgress({ depth: Number(d.depth ?? 0), evalText: (d.evaluation as { text?: string } | undefined)?.text, requestId: String(d.request_id) });
          } else if (d.origin === "watch") {
            setProgress({ depth: Number(d.depth ?? 0), evalText: (d.evaluation as { text?: string } | undefined)?.text });
            setAnalyzing(true);
          }
          break;
        }
        case "watch.position": {
          const rec = d.recognition as Recognition;
          const decision = d.decision as SafetyDecision | null;
          setScreenContext((d.context as ContextVerdict) ?? null);
          if (!rec || rec.status === "no_board") break;
          currentReq.current = null;
          const pos: PositionState = { fen: rec.fen, source: "screen", historyUci: [], historySan: (d.history_san as string[]) ?? [], recognition: rec };
          setPosition(pos);
          setExplanation(null);
          if (!decision?.allowed) hideRecommendations(decision);
          else {
            setBlocked(null);
            setAnalysis(null);
            if (rec.needs_confirmation || rec.status !== "ok") setPendingConfirm({ recognition: rec, context: d.context as ContextVerdict, decision, source: "screen" });
          }
          break;
        }
        case "analysis.result": {
          if (d.origin !== "watch") break;
          const res = d.result as Analysis;
          if (positionRef.current && res.fen === positionRef.current.fen) {
            setAnalysis(res);
            setAnalyzing(false);
            setProgress(null);
            if (settingsRef.current?.claude_auto_explain && res.engine.candidates.length) void runExplain(positionRef.current);
          }
          break;
        }
        case "analysis.blocked":
          hideRecommendations((d.decision as SafetyDecision) ?? null);
          setAnalyzing(false);
          break;
        case "watch.safety":
          hideRecommendations((d.decision as SafetyDecision) ?? null);
          setScreenContext((d.context as ContextVerdict) ?? null);
          break;
        case "safety.event":
          if (d.reason_code === "live_game_detected") {
            hideRecommendations({ allowed: false, reason_code: "live_game_lockout", message: "An online game in progress was detected. Engine recommendations are disabled until it ends.", source: String(d.source), context: null, lockout_remaining_s: 120 });
          }
          void refreshStatus();
          break;
        case "watch.started":
        case "watch.stopped":
          setWatch(d as unknown as WatchState);
          break;
        case "watch.error":
          setError(String(d.message ?? "Capture error"));
          break;
      }
    });
    stream.connect();
    return () => {
      off();
      offState();
      stream.close();
    };
  }, [api, hideRecommendations, refreshStatus, runExplain]);

  const locked = !!status?.safety.locked;
  // Never show recommendations while a live game lockout is active.
  useEffect(() => {
    if (locked && analysis) hideRecommendations({ allowed: false, reason_code: "live_game_lockout", message: "An online game in progress was detected. Engine recommendations are disabled until it ends.", source: "guardian", context: null, lockout_remaining_s: status?.safety.lockout_remaining_s ?? 0 });
  }, [locked, analysis, hideRecommendations, status?.safety.lockout_remaining_s]);

  const updateSettings = useCallback(
    async (patch: Partial<Settings>) => {
      if (!api) return null;
      const s = await api.patchSettings(patch);
      setSettings(s);
      return s;
    },
    [api],
  );

  const value: AppValue = {
    backend, api, connected, status, settings, position, analysis, analyzing, progress, blocked, error, explanation, explaining, watch,
    screenContext, pendingConfirm, locked, refreshStatus, updateSettings, analyzePosition, reanalyze, explain, captureOnce, selectRegion,
    startWatch, stopWatch, recognizeImage, confirmRecognition, dismissConfirm: () => setPendingConfirm(null), clearError: () => setError(null), reportError: setError,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
