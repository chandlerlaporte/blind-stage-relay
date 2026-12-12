/** Game Review: import (PGN or your finished online games), library, and a coach-style engine review. */
import { ArrowLeft, Bot, ChevronFirst, ChevronLast, ChevronLeft, ChevronRight, FileText, FileUp, Library, Play, RefreshCw, SkipBack, SkipForward, Sparkles, Trash2, X, Zap } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Arrow, Board } from "../../components/Board";
import { TableToggle } from "../../components/charts";
import { CoachCard, EvalGraph, EvalTable, GradeTable, MoveList } from "../../components/review";
import { Badge, Button, cx, Empty, IconButton, inputCls, Panel, Spinner } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import { uciSquares } from "../../lib/chess";
import { ApiError } from "../../services/api";
import type { ExplanationResult, GameDetail, GameRow, OnlineImportResult, OnlineSite, ReviewExplanation, ReviewJob, ReviewMove } from "../../services/types";

const MAX_PGN = 2_000_000;

const SITE_LABEL: Record<OnlineSite, string> = { chesscom: "Chess.com", lichess: "Lichess" };
const USERNAME_RE = /^[A-Za-z0-9_-]{2,30}$/;

/** One-click import of your latest finished games from the sites' public game archives. */
function OnlineGamesPanel({ onImported }: { onImported: (r: OnlineImportResult, openNewest: boolean) => void }) {
  const { api, settings, updateSettings } = useApp();
  const initialSite: OnlineSite = settings?.lichess_username && !settings?.chesscom_username ? "lichess" : "chesscom";
  const [site, setSite] = useState<OnlineSite>(initialSite);
  const saved = site === "chesscom" ? settings?.chesscom_username ?? "" : settings?.lichess_username ?? "";
  const [name, setName] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "good" | "bad"; text: string } | null>(null);
  useEffect(() => setName(saved), [saved]);
  const valid = USERNAME_RE.test(name.trim());

  const run = async (openNewest: boolean) => {
    if (!api || !valid) return;
    const user = name.trim();
    setBusy(true);
    setMsg(null);
    try {
      if (user !== saved) await updateSettings(site === "chesscom" ? { chesscom_username: user } : { lichess_username: user });
      const r = await api.importOnline(site, user, 10);
      if (!r.games.length) setMsg({ tone: "bad", text: `No finished games found for ${user} on ${SITE_LABEL[site]}.` });
      else setMsg({ tone: "good", text: `${r.imported} new game${r.imported === 1 ? "" : "s"} from ${SITE_LABEL[site]}${r.duplicates ? `, ${r.duplicates} already in the library` : ""}.` });
      onImported(r, openNewest);
    } catch (err) {
      setMsg({ tone: "bad", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const auto = settings?.auto_import_minutes ?? 0;
  return (
    <Panel title="My games">
      <div className="flex items-center gap-1" role="radiogroup" aria-label="Site">
        {(["chesscom", "lichess"] as const).map((k) => (
          <button
            key={k}
            type="button"
            role="radio"
            aria-checked={site === k}
            onClick={() => setSite(k)}
            className={cx("rounded-md border px-2 py-0.5 text-[12px]", site === k ? "border-series/60 bg-series/15 text-ink" : "border-line text-ink-2 hover:text-ink")}
          >
            {SITE_LABEL[k]}
          </button>
        ))}
      </div>
      <div className="mt-1.5 flex gap-1.5">
        <input
          aria-label={`${SITE_LABEL[site]} username`}
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void run(true)}
          placeholder={`${SITE_LABEL[site]} username`}
          autoComplete="off"
          spellCheck={false}
          className={cx(inputCls, "min-w-0 flex-1")}
        />
        <Button size="sm" variant="primary" disabled={!valid || busy} onClick={() => void run(true)} data-testid="review-latest">
          {busy ? <Spinner /> : <Zap size={13} aria-hidden />} Review my latest game
        </Button>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <Button size="sm" variant="ghost" disabled={!valid || busy} onClick={() => void run(false)}>
          <RefreshCw size={12} aria-hidden /> Get recent games
        </Button>
        <label className="flex items-center gap-1.5 text-[11.5px] text-ink-2">
          <input
            type="checkbox"
            checked={auto > 0}
            disabled={!valid}
            onChange={(e) => void updateSettings({ auto_import_minutes: e.target.checked ? 5 : 0, ...(name.trim() !== saved && valid ? (site === "chesscom" ? { chesscom_username: name.trim() } : { lichess_username: name.trim() }) : {}) })}
          />
          Check for new games every 5 minutes and review them
        </label>
      </div>
      {msg && <div className={cx("mt-1.5 text-[11.5px]", msg.tone === "good" ? "text-good" : "text-bad")}>{msg.text}</div>}
      <div className="mt-1 text-[10.5px] text-ink-3">Uses {SITE_LABEL[site]}'s public game archive: finished games only, no password or login.</div>
    </Panel>
  );
}

function ImportPanel({ onImported }: { onImported: (ids: number[]) => void }) {
  const { api } = useApp();
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<{ tone: "good" | "bad"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const doImport = async (pgn: string, source: "paste" | "file" | "sample") => {
    if (!api || !pgn.trim()) return;
    if (pgn.length > MAX_PGN) return setMsg({ tone: "bad", text: "That PGN is larger than 2 MB." });
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.importPgn(pgn, source);
      setMsg({ tone: "good", text: `Imported ${r.imported} game${r.imported === 1 ? "" : "s"}${r.duplicates ? `, ${r.duplicates} already in the library` : ""}.` });
      setText("");
      onImported(r.games.map((g) => g.id));
    } catch (err) {
      setMsg({ tone: "bad", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const loadSamples = async () => {
    if (!api) return;
    const { samples } = await api.samplePgns();
    await doImport(samples.map((s) => s.pgn).join("\n\n"), "sample");
  };

  return (
    <Panel title="Import PGN">
      <textarea
        aria-label="PGN text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Paste one or more PGN games…"
        className={cx(inputCls, "h-20 w-full resize-none py-1.5 font-mono text-[11px]")}
        spellCheck={false}
      />
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="primary" disabled={!text.trim() || busy} onClick={() => void doImport(text, "paste")}>
          {busy ? <Spinner /> : null} Import
        </Button>
        <Button size="sm" onClick={() => fileRef.current?.click()} disabled={busy}>
          <FileUp size={13} aria-hidden /> Open .pgn
        </Button>
        <Button size="sm" variant="ghost" onClick={() => void loadSamples()} disabled={busy}>
          <Library size={13} aria-hidden /> Sample games
        </Button>
        <input
          ref={fileRef}
          type="file"
          accept=".pgn,application/x-chess-pgn,text/plain"
          className="hidden"
          data-testid="pgn-input"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            if (f.size > MAX_PGN) return setMsg({ tone: "bad", text: "That file is larger than 2 MB." });
            void f.text().then((t) => doImport(t, "file"));
          }}
        />
      </div>
      {msg && <div className={cx("mt-1.5 text-[11.5px]", msg.tone === "good" ? "text-good" : "text-bad")}>{msg.text}</div>}
      <div className="mt-1 text-[10.5px] text-ink-3">Only finished games are reviewed. Unfinished online games are refused.</div>
    </Panel>
  );
}

function GameLibrary({ games, onOpen, onDelete }: { games: GameRow[]; onOpen: (id: number) => void; onDelete: (id: number) => void }) {
  if (!games.length) return <Empty title="No games yet">Import a PGN or load the sample games.</Empty>;
  return (
    <ul className="divide-y divide-line rounded-lg border border-line bg-panel-2/60" aria-label="Game library">
      {games.map((g) => (
        <li key={g.id} className="flex items-center gap-2 px-2.5 py-1.5">
          <button type="button" className="min-w-0 flex-1 text-left" onClick={() => onOpen(g.id)} data-testid={`game-${g.id}`}>
            <div className="truncate text-[12.5px] font-medium">
              {g.white ?? "?"} – {g.black ?? "?"} <span className="text-ink-2">{g.result}</span>
            </div>
            <div className="truncate text-[11px] text-ink-3">
              {[g.event, g.date, g.eco && `${g.eco} ${g.opening_name ?? ""}`, `${g.ply_count} plies`].filter(Boolean).join(" · ")}
            </div>
          </button>
          {g.reviews > 0 && <Badge tone="info">reviewed</Badge>}
          <IconButton label="Delete game" onClick={() => onDelete(g.id)}>
            <Trash2 size={13} />
          </IconButton>
        </li>
      ))}
    </ul>
  );
}

function ReviewSummary({ result, loading, onRun, aiAvailable, onJump }: { result: ExplanationResult<ReviewExplanation> | null; loading: boolean; onRun: (offline: boolean) => void; aiAvailable: boolean; onJump?: (ply: number) => void }) {
  if (!result)
    return (
      <div className="flex flex-wrap gap-2">
        {aiAvailable && (
          <Button size="sm" variant="primary" onClick={() => onRun(false)} disabled={loading}>
            {loading ? <Spinner /> : <Sparkles size={13} aria-hidden />} Coach's summary with Claude
          </Button>
        )}
        <Button size="sm" onClick={() => onRun(true)} disabled={loading}>
          <FileText size={13} aria-hidden /> Offline summary
        </Button>
      </div>
    );
  const e = result.explanation;
  const section = (title: string, body: React.ReactNode) => (
    <div>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-2">{title}</div>
      <div className="mt-0.5 text-[12.5px] leading-relaxed">{body}</div>
    </div>
  );
  return (
    <div className="space-y-2.5" data-testid="review-explanation">
      <div className="flex items-center gap-1.5 text-xs">
        {result.generator === "claude" ? <Bot size={14} className="text-series" aria-hidden /> : <FileText size={14} aria-hidden />}
        <span className="font-medium">{result.generator === "claude" ? "Claude" : "Offline summary"}</span>
        {result.status === "unverified" && <Badge tone="warn">partly unverified</Badge>}
      </div>
      <p className="text-[12.5px] leading-relaxed">{e.overview}</p>
      {section(
        "Strongest moments",
        <ul className="space-y-1">
          {e.strongest_moments.map((m) => (
            <li key={m.ply}>
              <button type="button" className="font-semibold text-good hover:underline" onClick={() => onJump?.(m.ply)}>{m.san}</button> {m.explanation}
            </li>
          ))}
        </ul>,
      )}
      {section(
        "Key mistakes",
        <ul className="space-y-1">
          {e.key_mistakes.map((m) => (
            <li key={m.ply}>
              <button type="button" className="font-semibold text-bad hover:underline" onClick={() => onJump?.(m.ply)}>{m.san}</button>
              {m.better && <span className="text-ink-2"> (better {m.better})</span>} {m.explanation}
            </li>
          ))}
        </ul>,
      )}
      {e.missed_opportunities.length > 0 &&
        section(
          "Missed opportunities",
          <ul className="space-y-1">
            {e.missed_opportunities.map((m) => (
              <li key={m.ply}>
                <button type="button" className="font-semibold text-gold hover:underline" onClick={() => onJump?.(m.ply)}>{m.missed}</button> {m.explanation}
              </li>
            ))}
          </ul>,
        )}
      {section("Opening", e.opening_observations)}
      {section("Middlegame", e.middlegame_observations)}
      {section("Endgame", e.endgame_observations)}
      {section(
        "What to study",
        <div className="flex flex-wrap gap-1">
          {e.learning_topics.map((t) => (
            <Badge key={t} tone="info">
              {t}
            </Badge>
          ))}
        </div>,
      )}
      {e.uncertainty_notes.length > 0 && <div className="text-[11px] text-ink-3">{e.uncertainty_notes.join(" ")}</div>}
    </div>
  );
}

const KEY_CATEGORIES = new Set(["blunder", "mistake", "inaccuracy", "brilliant", "strong"]);
const isKeyMove = (m: ReviewMove) => KEY_CATEGORIES.has(m.category) || m.missed_tactic;

function GameView({ detail, onBack, onReload, autoStart }: { detail: GameDetail; onBack: () => void; onReload: () => Promise<void>; autoStart?: boolean }) {
  const { api, status, locked } = useApp();
  const review = detail.review;
  const maxPly = detail.moves.length;
  const [ply, setPly] = useState(maxPly);
  const [job, setJob] = useState<ReviewJob | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [table, setTable] = useState(false);
  const [summary, setSummary] = useState<ExplanationResult<ReviewExplanation> | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [orientation, setOrientation] = useState<"white" | "black">("white");
  const startedRef = useRef(false);

  useEffect(() => setPly(review ? 0 : maxPly), [detail.game.id, review, maxPly]);
  useEffect(() => setSummary(null), [detail.game.id, review]);

  const start = useCallback(
    async (force = false) => {
      if (!api) return;
      setErr(null);
      try {
        setJob(await api.startReview(detail.game.id, force));
        setWaiting(false);
      } catch (e) {
        setErr(e instanceof ApiError ? e.message : String(e));
      }
    },
    [api, detail.game.id],
  );

  // "Review my latest game" opens the game with autoStart: begin at once (or as soon as allowed).
  useEffect(() => {
    if (!autoStart || review || startedRef.current || !status?.engine.running) return;
    startedRef.current = true;
    if (locked) setWaiting(true);
    else void start();
  }, [autoStart, review, status?.engine.running, locked, start]);

  // A review refused by the fair-play gate waits for the lockout to end, then starts by itself.
  useEffect(() => {
    if (!waiting || locked) return;
    const t = setTimeout(() => void start(), 1500);
    return () => clearTimeout(t);
  }, [waiting, locked, start]);

  useEffect(() => {
    if (!api || !job || !["queued", "running"].includes(job.status)) return;
    const t = setTimeout(async () => {
      try {
        const j = await api.reviewJob(job.id);
        setJob(j);
        if (j.status === "complete") await onReload();
        if (j.status === "blocked") setWaiting(true);
        if (j.status === "failed") setErr(j.message);
      } catch (e) {
        setErr(String(e));
      }
    }, 500);
    return () => clearTimeout(t);
  }, [api, job, onReload]);

  const runSummary = useCallback(
    async (offline: boolean) => {
      if (!api) return;
      setSummaryLoading(true);
      try {
        setSummary(await api.explainReview(detail.game.id, offline));
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e));
      } finally {
        setSummaryLoading(false);
      }
    },
    [api, detail.game.id],
  );
  // The offline game summary is free and instant, so it loads with the review.
  useEffect(() => {
    if (review && !summary && !summaryLoading) void runSummary(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [review]);

  const go = useCallback((p: number) => setPly(Math.max(0, Math.min(maxPly, p))), [maxPly]);
  const keyPlies = useMemo(() => (review ? review.moves.filter(isKeyMove).map((m) => m.ply) : []), [review]);
  const nextKey = keyPlies.find((p) => p > ply);
  const prevKey = [...keyPlies].reverse().find((p) => p < ply);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input,textarea,select")) return;
      if (e.key === "ArrowLeft") go(ply - 1);
      else if (e.key === "ArrowRight") go(ply + 1);
      else if (e.key === "Home") go(0);
      else if (e.key === "End") go(maxPly);
      else if (e.key === "ArrowDown" && nextKey !== undefined) go(nextKey);
      else if (e.key === "ArrowUp" && prevKey !== undefined) go(prevKey);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, ply, maxPly, nextKey, prevKey]);

  const move = ply > 0 ? detail.moves[ply - 1] : null;
  const rmove = ply > 0 ? review?.moves[ply - 1] : undefined;
  const fen = move ? move.fen_after : detail.start_fen;
  const arrows = useMemo<Arrow[]>(() => {
    const out: Arrow[] = [];
    if (!rmove) return out;
    if (rmove.best_uci && rmove.best_uci !== rmove.uci && !["book", "best", "brilliant", "strong"].includes(rmove.category)) {
      const b = uciSquares(rmove.best_uci);
      if (b) out.push({ ...b, color: "#53c556", opacity: 0.7, width: 0.8 });
    }
    if (rmove.reply_uci && ["inaccuracy", "mistake", "blunder"].includes(rmove.category)) {
      const r = uciSquares(rmove.reply_uci);
      if (r) out.push({ ...r, color: "#dc3c3d", opacity: 0.6, width: 0.7, dashed: true });
    }
    return out;
  }, [rmove]);
  const played = move ? uciSquares(move.uci) : null;
  const highlights = played ? [played.from, played.to].map((sq) => ({ square: sq, color: "rgba(224,179,65,0.35)" })) : [];
  const g = detail.game;
  const running = job && ["queued", "running"].includes(job.status);
  const whiteName = g.white ?? "White";
  const blackName = g.black ?? "Black";

  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-2">
        <IconButton label="Back to library" onClick={onBack}>
          <ArrowLeft size={14} />
        </IconButton>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-semibold">
            {whiteName}
            {g.white_elo ? ` (${g.white_elo})` : ""} – {blackName}
            {g.black_elo ? ` (${g.black_elo})` : ""} <span className="text-ink-2">{g.result}</span>
          </div>
          <div className="truncate text-[11px] text-ink-3">{[g.event, g.site, g.date, review?.opening ? `${review.opening.eco} ${review.opening.name}` : g.opening_name].filter(Boolean).join(" · ")}</div>
        </div>
      </div>

      <Board fen={fen} orientation={orientation} arrows={arrows} highlights={highlights} className="w-full rounded-md" label={move ? `Position after ${move.san}` : "Start position"} />
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-0.5" role="group" aria-label="Navigate moves">
          <IconButton label="First move" onClick={() => go(0)}>
            <ChevronFirst size={15} />
          </IconButton>
          <IconButton label="Previous move" onClick={() => go(ply - 1)}>
            <ChevronLeft size={15} />
          </IconButton>
          <IconButton label="Next move" onClick={() => go(ply + 1)}>
            <ChevronRight size={15} />
          </IconButton>
          <IconButton label="Last move" onClick={() => go(maxPly)}>
            <ChevronLast size={15} />
          </IconButton>
          <span className="tabular ml-1 text-[11px] text-ink-3">
            {ply}/{maxPly}
          </span>
        </div>
        <div className="flex items-center gap-0.5">
          {review && (
            <>
              <IconButton label="Previous key moment" onClick={() => prevKey !== undefined && go(prevKey)} disabled={prevKey === undefined}>
                <SkipBack size={14} />
              </IconButton>
              <Button size="sm" variant="ghost" onClick={() => nextKey !== undefined && go(nextKey)} disabled={nextKey === undefined} data-testid="next-key">
                Next key moment <SkipForward size={13} aria-hidden />
              </Button>
            </>
          )}
          <Button size="sm" variant="ghost" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>
            Flip
          </Button>
        </div>
      </div>

      {rmove && <CoachCard move={rmove} onJump={go} />}
      {review && ply === 0 && (
        <div className="rounded-lg border border-line bg-panel-2/70 px-3 py-2 text-[12.5px] leading-relaxed" data-testid="review-intro">
          {summary ? summary.explanation.overview : summaryLoading ? <span className="text-ink-2">Writing the summary…</span> : null}
          <div className="mt-1 text-[11px] text-ink-3">Step through the moves with → or jump between key moments with ↓ / ↑.</div>
        </div>
      )}

      {!review && (
        <Panel title="Engine review">
          {waiting || (locked && !running) ? (
            <div className="space-y-1 text-[12px] text-ink-2" aria-live="polite" data-testid="review-waiting">
              <div className="flex items-center gap-2">
                <Spinner /> Waiting for the live-game lockout to end…
              </div>
              <div className="text-[11px] text-ink-3">
                A chess site's play page was visible{status?.safety.lockout_remaining_s ? ` (${Math.ceil(status.safety.lockout_remaining_s)} s left)` : ""}. The review starts by itself two minutes after no live game is on screen; leave the play page (for example, open your game archive) to start sooner.
              </div>
            </div>
          ) : running ? (
            <div className="space-y-1.5" aria-live="polite">
              <div className="flex items-center gap-2 text-[12px] text-ink-2">
                <Spinner /> Reviewing move {job!.done} of {job!.total}…
                <Button size="sm" variant="ghost" onClick={() => api && job && void api.cancelReview(job.id)}>
                  <X size={12} aria-hidden /> Cancel
                </Button>
              </div>
              <div className="h-1 overflow-hidden rounded bg-white/6">
                <div className="h-full bg-series transition-all" style={{ width: `${job!.total ? (job!.done / job!.total) * 100 : 0}%` }} />
              </div>
            </div>
          ) : (
            <Button variant="primary" size="sm" onClick={() => void start()} disabled={!status?.engine.running}>
              <Play size={13} aria-hidden /> Review this game
            </Button>
          )}
        </Panel>
      )}
      {err && <div className="rounded-md border border-bad/30 bg-bad-fill/10 px-2.5 py-1.5 text-[12px] text-bad">{err}</div>}

      {review && (
        <>
          <Panel title="Game report">
            <GradeTable review={review} white={whiteName} black={blackName} />
          </Panel>
          <Panel title="Evaluation" right={<TableToggle table={table} onChange={setTable} />}>
            {table ? <EvalTable review={review} /> : <EvalGraph review={review} selected={ply} onSelect={go} />}
          </Panel>
          <Panel title="Moves">
            <div className="max-h-64 overflow-auto pr-1">
              <MoveList moves={review.moves} selected={ply} onSelect={go} />
            </div>
          </Panel>
          <Panel title="Coach's summary">
            <ReviewSummary result={summary} loading={summaryLoading} onRun={(o) => void runSummary(o)} aiAvailable={!!status?.ai.available} onJump={go} />
          </Panel>
          <div className="text-[10.5px] text-ink-3">
            Reviewed by {review.engine} at depth {review.config.depth}. Grades come only from changes in the engine's evaluation; comments restate the engine's lines.{" "}
            <button type="button" className="underline hover:text-ink-2" onClick={() => void start(true)}>
              Review again
            </button>
          </div>
        </>
      )}
    </div>
  );
}

const AUTO_SITES: OnlineSite[] = ["chesscom", "lichess"];

export function ReviewTab() {
  const { api, connected, settings } = useApp();
  const [games, setGames] = useState<GameRow[]>([]);
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [autoStart, setAutoStart] = useState(false);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ id: number; text: string } | null>(null);
  const detailRef = useRef<GameDetail | null>(null);
  detailRef.current = detail;

  const refresh = useCallback(async () => {
    if (!api) return;
    try {
      setGames((await api.games()).games);
    } catch (e) {
      setLoadErr(String(e));
    }
  }, [api]);

  useEffect(() => {
    if (connected) void refresh();
  }, [connected, refresh]);

  const open = useCallback(
    async (id: number, start = false) => {
      if (!api) return;
      try {
        const d = await api.game(id);
        setAutoStart(start && !d.review);
        setDetail(d);
      } catch (e) {
        setLoadErr(e instanceof Error ? e.message : String(e));
      }
    },
    [api],
  );

  const onOnline = useCallback(
    (r: OnlineImportResult, openNewest: boolean) => {
      void refresh();
      if (openNewest && r.newest_id !== null) void open(r.newest_id, true);
    },
    [open, refresh],
  );

  // Optional background check for newly finished games while this tab is open.
  const minutes = settings?.auto_import_minutes ?? 0;
  useEffect(() => {
    if (!api || !connected || minutes <= 0) return;
    const accounts = AUTO_SITES.map((site) => ({ site, user: site === "chesscom" ? settings?.chesscom_username : settings?.lichess_username })).filter((a) => a.user);
    if (!accounts.length) return;
    let stopped = false;
    const tick = async () => {
      for (const a of accounts) {
        try {
          const r = await api.importOnline(a.site, a.user as string, 5);
          if (stopped || !r.imported || r.newest_id === null) continue;
          await refresh();
          const newest = r.games[0];
          if (!detailRef.current && settings?.auto_review_new_games) void open(r.newest_id, true);
          else setNotice({ id: r.newest_id, text: `New game: ${newest.white ?? "?"} – ${newest.black ?? "?"} ${newest.result}` });
        } catch {
          /* offline or rate limited: try again next time */
        }
      }
    };
    void tick();
    const t = setInterval(() => void tick(), minutes * 60_000);
    return () => {
      stopped = true;
      clearInterval(t);
    };
  }, [api, connected, minutes, settings?.chesscom_username, settings?.lichess_username, settings?.auto_review_new_games, open, refresh]);

  const noticeBar = notice && (
    <div className="flex items-center gap-2 rounded-md border border-series/40 bg-series/10 px-2.5 py-1.5 text-[12px]" role="status">
      <span className="min-w-0 flex-1 truncate">{notice.text}</span>
      <Button size="sm" variant="primary" onClick={() => { const id = notice.id; setNotice(null); void open(id, true); }}>
        Review
      </Button>
      <IconButton label="Dismiss" onClick={() => setNotice(null)}>
        <X size={12} />
      </IconButton>
    </div>
  );

  if (detail)
    return (
      <div className="space-y-2.5">
        {noticeBar}
        <GameView
          detail={detail}
          autoStart={autoStart}
          onBack={() => {
            setDetail(null);
            setAutoStart(false);
            void refresh();
          }}
          onReload={() => open(detail.game.id)}
        />
      </div>
    );
  return (
    <div className="space-y-2.5">
      {noticeBar}
      <OnlineGamesPanel onImported={onOnline} />
      <ImportPanel
        onImported={(ids) => {
          void refresh();
          if (ids.length === 1) void open(ids[0]);
        }}
      />
      {loadErr && <div className="text-[12px] text-bad">{loadErr}</div>}
      <GameLibrary
        games={games}
        onOpen={(id) => void open(id)}
        onDelete={async (id) => {
          if (!api || !window.confirm("Delete this game and its review?")) return;
          await api.deleteGame(id);
          void refresh();
        }}
      />
    </div>
  );
}
