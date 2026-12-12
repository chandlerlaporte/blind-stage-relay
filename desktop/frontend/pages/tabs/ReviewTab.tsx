/** Game Review: PGN import, library, engine review with eval graph, move grades and a Claude summary. */
import { ArrowLeft, Bot, ChevronFirst, ChevronLast, ChevronLeft, ChevronRight, FileText, FileUp, Library, Play, Sparkles, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Arrow, Board } from "../../components/Board";
import { TableToggle } from "../../components/charts";
import { CategoryBadge, EvalGraph, EvalTable, MoveList } from "../../components/review";
import { Badge, Button, cx, Empty, IconButton, inputCls, Panel, Spinner } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import { uciSquares } from "../../lib/chess";
import { ApiError } from "../../services/api";
import type { ExplanationResult, GameDetail, GameRow, ReviewExplanation, ReviewJob } from "../../services/types";

const MAX_PGN = 2_000_000;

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
    <Panel title="Import games">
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

function ReviewSummary({ result, loading, onRun, aiAvailable }: { result: ExplanationResult<ReviewExplanation> | null; loading: boolean; onRun: (offline: boolean) => void; aiAvailable: boolean }) {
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
              <span className="font-semibold text-good">{m.san}</span> {m.explanation}
            </li>
          ))}
        </ul>,
      )}
      {section(
        "Key mistakes",
        <ul className="space-y-1">
          {e.key_mistakes.map((m) => (
            <li key={m.ply}>
              <span className="font-semibold text-bad">{m.san}</span>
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
                <span className="font-semibold text-gold">{m.missed}</span> {m.explanation}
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

function GameView({ detail, onBack, onReload }: { detail: GameDetail; onBack: () => void; onReload: () => Promise<void> }) {
  const { api, status, locked } = useApp();
  const review = detail.review;
  const maxPly = detail.moves.length;
  const [ply, setPly] = useState(maxPly);
  const [job, setJob] = useState<ReviewJob | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const [summary, setSummary] = useState<ExplanationResult<ReviewExplanation> | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [orientation, setOrientation] = useState<"white" | "black">("white");

  useEffect(() => setPly(review ? 0 : maxPly), [detail.game.id, review, maxPly]);

  const start = async (force = false) => {
    if (!api) return;
    setErr(null);
    try {
      setJob(await api.startReview(detail.game.id, force));
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    }
  };

  useEffect(() => {
    if (!api || !job || !["queued", "running"].includes(job.status)) return;
    const t = setTimeout(async () => {
      try {
        const j = await api.reviewJob(job.id);
        setJob(j);
        if (j.status === "complete") await onReload();
        if (j.status === "failed" || j.status === "blocked") setErr(j.message);
      } catch (e) {
        setErr(String(e));
      }
    }, 600);
    return () => clearTimeout(t);
  }, [api, job, onReload]);

  const runSummary = async (offline: boolean) => {
    if (!api) return;
    setSummaryLoading(true);
    try {
      setSummary(await api.explainReview(detail.game.id, offline));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSummaryLoading(false);
    }
  };

  const go = useCallback((p: number) => setPly(Math.max(0, Math.min(maxPly, p))), [maxPly]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input,textarea,select")) return;
      if (e.key === "ArrowLeft") go(ply - 1);
      else if (e.key === "ArrowRight") go(ply + 1);
      else if (e.key === "Home") go(0);
      else if (e.key === "End") go(maxPly);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, ply, maxPly]);

  const move = ply > 0 ? detail.moves[ply - 1] : null;
  const rmove = ply > 0 ? review?.moves[ply - 1] : undefined;
  const fen = move ? move.fen_after : detail.start_fen;
  const arrows = useMemo<Arrow[]>(() => {
    const out: Arrow[] = [];
    if (rmove && rmove.best_uci && rmove.best_uci !== rmove.uci && !["book", "best"].includes(rmove.category)) {
      const b = uciSquares(rmove.best_uci);
      if (b) out.push({ ...b, color: "#53c556", opacity: 0.55, width: 0.75, dashed: true });
    }
    return out;
  }, [rmove]);
  const played = move ? uciSquares(move.uci) : null;
  const highlights = played ? [played.from, played.to].map((s) => ({ square: s, color: "rgba(224,179,65,0.35)" })) : [];
  const g = detail.game;
  const running = job && ["queued", "running"].includes(job.status);

  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-2">
        <IconButton label="Back to library" onClick={onBack}>
          <ArrowLeft size={14} />
        </IconButton>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-semibold">
            {g.white ?? "?"}
            {g.white_elo ? ` (${g.white_elo})` : ""} – {g.black ?? "?"}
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
        <Button size="sm" variant="ghost" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>
          Flip
        </Button>
      </div>

      {rmove && (
        <div className="rounded-lg border border-line bg-panel-2/70 px-3 py-2 text-[12px]" data-testid="move-detail">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold">
              {rmove.move_number}
              {rmove.color === "white" ? "." : "..."} {rmove.san}
            </span>
            <CategoryBadge category={rmove.category} />
            {rmove.missed_tactic && <CategoryBadge category="missed_tactic" />}
            <span className="tabular text-ink-2">
              {rmove.eval_before_text} → {rmove.eval_after_text}
            </span>
          </div>
          {rmove.best_san && rmove.best_san !== rmove.san && !["book"].includes(rmove.category) && (
            <div className="mt-1 text-ink-2">
              Engine preferred <span className="font-semibold text-ink">{rmove.best_san}</span> ({rmove.best_eval_text}){rmove.best_line_san.length > 1 && <span className="text-ink-3">: {rmove.best_line_san.slice(0, 6).join(" ")}</span>}
            </div>
          )}
          {rmove.motif && <div className="mt-0.5 text-gold">{rmove.motif.replace(/_/g, " ")}</div>}
        </div>
      )}

      {!review && (
        <Panel title="Engine review">
          {locked ? (
            <div className="text-[12px] text-ink-2">Reviews are paused while a live online game is detected.</div>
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
          <div className="grid grid-cols-2 gap-2">
            {(["white", "black"] as const).map((side) => {
              const s = review.summary[side];
              return (
                <div key={side} className="rounded-lg border border-line bg-panel-2/70 px-2.5 py-2">
                  <div className="text-[10.5px] uppercase tracking-wider text-ink-3">{side === "white" ? g.white ?? "White" : g.black ?? "Black"}</div>
                  <div className="tabular text-[18px] font-semibold">{s.accuracy !== null ? `${s.accuracy.toFixed(1)}%` : "-"}</div>
                  <div className="tabular text-[11px] text-ink-2">accuracy · ACPL {s.acpl?.toFixed(0) ?? "-"}</div>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {(["blunder", "mistake", "inaccuracy"] as const).map((c) =>
                      s.counts[c] ? (
                        <span key={c} className="flex items-center gap-0.5 text-[11px]">
                          <CategoryBadge category={c} compact /> {s.counts[c]}
                        </span>
                      ) : null,
                    )}
                    {s.counts.missed_tactic ? (
                      <span className="flex items-center gap-0.5 text-[11px]">
                        <CategoryBadge category="missed_tactic" compact /> {s.counts.missed_tactic}
                      </span>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
          <Panel title="Evaluation" right={<TableToggle table={table} onChange={setTable} />}>
            {table ? <EvalTable review={review} /> : <EvalGraph review={review} selected={ply} onSelect={go} />}
          </Panel>
          {review.critical_moments.length > 0 && (
            <Panel title="Turning points">
              <ul className="space-y-1 text-[12px]">
                {review.critical_moments.map((c) => (
                  <li key={c.ply}>
                    <button type="button" className="flex items-center gap-1.5 hover:text-ink" onClick={() => go(c.ply)}>
                      <span className="tabular w-10 text-ink-3">ply {c.ply}</span>
                      <span className="font-semibold">{c.san}</span>
                      <span className="text-ink-2">({c.color})</span>
                      <span className="tabular text-ink-3">swing {Math.abs(c.swing).toFixed(0)}%</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
          <Panel title="Moves">
            <div className="max-h-64 overflow-auto pr-1">
              <MoveList moves={review.moves} selected={ply} onSelect={go} />
            </div>
          </Panel>
          <Panel title="Coach's summary">
            <ReviewSummary result={summary} loading={summaryLoading} onRun={(o) => void runSummary(o)} aiAvailable={!!status?.ai.available} />
          </Panel>
          <div className="text-[10.5px] text-ink-3">
            Reviewed by {review.engine} at depth {review.config.depth}. Grades come only from changes in the engine's evaluation.{" "}
            <button type="button" className="underline hover:text-ink-2" onClick={() => void start(true)}>
              Review again
            </button>
          </div>
        </>
      )}
    </div>
  );
}

export function ReviewTab() {
  const { api, connected } = useApp();
  const [games, setGames] = useState<GameRow[]>([]);
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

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
    async (id: number) => {
      if (!api) return;
      try {
        setDetail(await api.game(id));
      } catch (e) {
        setLoadErr(e instanceof Error ? e.message : String(e));
      }
    },
    [api],
  );

  if (detail)
    return (
      <GameView
        detail={detail}
        onBack={() => {
          setDetail(null);
          void refresh();
        }}
        onReload={() => open(detail.game.id)}
      />
    );
  return (
    <div className="space-y-2.5">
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
