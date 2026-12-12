/** Game-review visuals: category badges, eval graph and move list. */
import { useMemo, useRef, useState } from "react";

import type { MoveCategory, Review, ReviewMove } from "../services/types";
import { cx } from "./ui";

export const CATEGORY: Record<MoveCategory | "missed_tactic", { label: string; symbol: string; cls: string; color: string }> = {
  brilliant: { label: "Brilliant", symbol: "!!", cls: "border-gold/40 bg-gold/15 text-gold", color: "#e0b341" },
  strong: { label: "Great", symbol: "!", cls: "border-good/35 bg-good/12 text-good", color: "#53c556" },
  best: { label: "Best", symbol: "★", cls: "border-good/35 bg-good/12 text-good", color: "#53c556" },
  excellent: { label: "Excellent", symbol: "✓✓", cls: "border-good/25 bg-good/8 text-good", color: "#53c556" },
  good: { label: "Good", symbol: "✓", cls: "border-line-2 bg-white/5 text-ink-2", color: "#9aa0a6" },
  book: { label: "Book", symbol: "B", cls: "border-line-2 bg-white/5 text-ink-2", color: "#9aa0a6" },
  inaccuracy: { label: "Inaccuracy", symbol: "?!", cls: "border-warn/40 bg-warn/12 text-warn", color: "#fbb315" },
  mistake: { label: "Mistake", symbol: "?", cls: "border-serious/40 bg-serious/12 text-serious", color: "#f18a59" },
  blunder: { label: "Blunder", symbol: "??", cls: "border-bad/45 bg-bad-fill/18 text-bad", color: "#dc3c3d" },
  missed_tactic: { label: "Missed tactic", symbol: "⚑", cls: "border-gold/40 bg-gold/12 text-gold", color: "#e0b341" },
};

/** Order of the grade table, best to worst. */
export const GRADE_ROWS: (MoveCategory | "missed_tactic")[] = ["brilliant", "strong", "best", "excellent", "good", "book", "inaccuracy", "mistake", "missed_tactic", "blunder"];

export function CategoryBadge({ category, compact }: { category: MoveCategory | "missed_tactic"; compact?: boolean }) {
  const c = CATEGORY[category];
  return (
    <span className={cx("inline-flex items-center gap-1 rounded border px-1 text-[10.5px] font-semibold leading-4", c.cls)} title={c.label}>
      <span aria-hidden>{c.symbol}</span>
      {compact ? <span className="sr-only">{c.label}</span> : <span className="font-medium">{c.label}</span>}
    </span>
  );
}

const MARKED: MoveCategory[] = ["blunder", "mistake", "inaccuracy", "brilliant"];

interface GraphProps {
  review: Review;
  selected: number;
  onSelect: (ply: number) => void;
  height?: number;
}

/** White's win chance per ply (single series), with the 50% line and markers for graded moves. */
export function EvalGraph({ review, selected, onSelect, height = 132 }: GraphProps) {
  const W = 400;
  const H = height;
  const pad = { l: 26, r: 6, t: 8, b: 16 };
  const pts = review.graph;
  const maxPly = Math.max(1, pts[pts.length - 1]?.ply ?? 1);
  const x = (ply: number) => pad.l + (ply / maxPly) * (W - pad.l - pad.r);
  const y = (win: number) => pad.t + (1 - win / 100) * (H - pad.t - pad.b);
  const [hover, setHover] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const moveByPly = useMemo(() => new Map(review.moves.map((m) => [m.ply, m])), [review.moves]);

  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.ply).toFixed(1)},${y(p.white_win).toFixed(1)}`).join("");
  const area = pts.length ? `${line}L${x(pts[pts.length - 1].ply).toFixed(1)},${y(0)}L${x(pts[0].ply).toFixed(1)},${y(0)}Z` : "";
  const markers = review.moves.filter((m) => MARKED.includes(m.category) || m.missed_tactic);
  const present = Array.from(new Set(markers.map((m) => (MARKED.includes(m.category) ? m.category : "missed_tactic")))) as (MoveCategory | "missed_tactic")[];

  const plyFromEvent = (clientX: number) => {
    const svg = svgRef.current;
    if (!svg) return null;
    const rect = svg.getBoundingClientRect();
    const vx = ((clientX - rect.left) / rect.width) * W;
    const ply = Math.round(((vx - pad.l) / (W - pad.l - pad.r)) * maxPly);
    return Math.max(0, Math.min(maxPly, ply));
  };

  const active = hover ?? null;
  const activePoint = active !== null ? pts.find((p) => p.ply === active) : null;
  const activeMove = active !== null ? moveByPly.get(active) : undefined;

  return (
    <div className="relative" data-testid="eval-graph">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className="block w-full cursor-crosshair rounded-md bg-panel"
        role="img"
        aria-label={`Evaluation graph: White's winning chances over ${maxPly} plies. Final evaluation ${review.final_eval_text}.`}
        onMouseMove={(e) => setHover(plyFromEvent(e.clientX))}
        onMouseLeave={() => setHover(null)}
        onClick={(e) => {
          const p = plyFromEvent(e.clientX);
          if (p !== null) onSelect(p);
        }}
      >
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} stroke={v === 50 ? "#4a4f56" : "#2a2e33"} strokeWidth={1} strokeDasharray={v === 50 ? "3 3" : undefined} />
            <text x={pad.l - 4} y={y(v) + 3} fontSize={8.5} textAnchor="end" fill="#6b7177">
              {v}%
            </text>
          </g>
        ))}
        <text x={pad.l} y={H - 3} fontSize={8.5} fill="#6b7177">
          start
        </text>
        <text x={W - pad.r} y={H - 3} fontSize={8.5} fill="#6b7177" textAnchor="end">
          ply {maxPly}
        </text>
        <path d={area} fill="#338ced" opacity={0.1} />
        <path d={line} fill="none" stroke="#338ced" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <line x1={x(selected)} x2={x(selected)} y1={pad.t} y2={H - pad.b} stroke="#e8eaed" strokeOpacity={0.45} strokeWidth={1} />
        {markers.map((m) => {
          const cat = MARKED.includes(m.category) ? m.category : "missed_tactic";
          return <circle key={m.ply} cx={x(m.ply)} cy={y(m.white_win_after)} r={4.5} fill={CATEGORY[cat].color} stroke="#15171a" strokeWidth={2} />;
        })}
        {activePoint && (
          <g pointerEvents="none">
            <line x1={x(activePoint.ply)} x2={x(activePoint.ply)} y1={pad.t} y2={H - pad.b} stroke="#9aa0a6" strokeWidth={1} />
            <circle cx={x(activePoint.ply)} cy={y(activePoint.white_win)} r={4} fill="#338ced" stroke="#15171a" strokeWidth={2} />
          </g>
        )}
      </svg>
      {activePoint && (
        <div
          className="pointer-events-none absolute top-1 z-10 rounded-md border border-line-2 bg-panel-2/95 px-2 py-1 text-[11px] shadow-lg"
          style={{ left: `${Math.min(70, Math.max(2, (x(activePoint.ply) / W) * 100 - 10))}%` }}
          role="status"
        >
          <div className="font-medium text-ink">
            {activeMove ? `${activeMove.move_number}${activeMove.color === "white" ? "." : "..."} ${activeMove.san}` : "Start position"}
          </div>
          <div className="tabular text-ink-2">
            {activeMove ? activeMove.eval_after_text : review.moves[0]?.eval_before_text} · White {activePoint.white_win.toFixed(0)}%
          </div>
          {activeMove && (MARKED.includes(activeMove.category) || activeMove.missed_tactic) && (
            <div className="mt-0.5">
              <CategoryBadge category={MARKED.includes(activeMove.category) ? activeMove.category : "missed_tactic"} />
            </div>
          )}
        </div>
      )}
      {present.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[10.5px] text-ink-2" aria-label="Marker legend">
          {present.map((c) => (
            <span key={c} className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full" style={{ background: CATEGORY[c].color }} aria-hidden />
              {CATEGORY[c].symbol} {CATEGORY[c].label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function EvalTable({ review }: { review: Review }) {
  return (
    <div className="max-h-56 overflow-auto rounded-md border border-line">
      <table className="w-full text-[11.5px]">
        <caption className="sr-only">Evaluation after each move</caption>
        <thead className="sticky top-0 bg-panel-2 text-ink-2">
          <tr>
            <th className="px-2 py-1 text-left font-medium">Move</th>
            <th className="px-2 py-1 text-right font-medium">Eval</th>
            <th className="px-2 py-1 text-right font-medium">White win</th>
            <th className="px-2 py-1 text-left font-medium">Grade</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {review.moves.map((m) => (
            <tr key={m.ply} className="border-t border-line">
              <td className="px-2 py-0.5">
                {m.move_number}
                {m.color === "white" ? "." : "..."} {m.san}
              </td>
              <td className="px-2 py-0.5 text-right">{m.eval_after_text}</td>
              <td className="px-2 py-0.5 text-right">{m.white_win_after.toFixed(0)}%</td>
              <td className="px-2 py-0.5">{CATEGORY[m.category].label}{m.missed_tactic ? ", missed tactic" : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MoveList({ moves, selected, onSelect }: { moves: ReviewMove[]; selected: number; onSelect: (ply: number) => void }) {
  const rows: { n: number; w?: ReviewMove; b?: ReviewMove }[] = [];
  for (const m of moves) {
    let row = rows[rows.length - 1];
    if (!row || row.n !== m.move_number || (m.color === "white" && row.w)) {
      row = { n: m.move_number };
      rows.push(row);
    }
    if (m.color === "white") row.w = m;
    else row.b = m;
  }
  const cell = (m?: ReviewMove) =>
    m ? (
      <button
        type="button"
        onClick={() => onSelect(m.ply)}
        aria-current={selected === m.ply ? "step" : undefined}
        data-testid={`move-${m.ply}`}
        className={cx("flex min-h-6 w-full items-center gap-1 rounded px-1.5 text-left text-[12px]", selected === m.ply ? "bg-series/25 text-ink" : "hover:bg-white/6 text-ink")}
      >
        <span className="font-medium">{m.san}</span>
        {(MARKED.includes(m.category) || m.category === "best" || m.category === "strong") && <CategoryBadge category={m.category} compact />}
        {m.missed_tactic && <CategoryBadge category="missed_tactic" compact />}
      </button>
    ) : (
      <span />
    );
  return (
    <ol className="grid grid-cols-[28px_1fr_1fr] gap-x-1 gap-y-0.5" aria-label="Moves">
      {rows.map((r) => (
        <li key={`${r.n}-${r.w?.ply ?? r.b?.ply}`} className="contents">
          <span className="tabular pt-1 text-right text-[11px] text-ink-3">{r.n}.</span>
          {cell(r.w)}
          {cell(r.b)}
        </li>
      ))}
    </ol>
  );
}

/** The coach's comment for one move: grade, headline and the engine-grounded explanation. */
export function CoachCard({ move, onJump }: { move: ReviewMove; onJump?: (ply: number) => void }) {
  const c = move.comment;
  const label = `${move.move_number}${move.color === "white" ? "." : "..."} ${move.san}`;
  return (
    <div className="rounded-lg border border-line bg-panel-2/70 px-3 py-2" data-testid="coach-card" aria-live="polite">
      <div className="flex flex-wrap items-center gap-1.5">
        <CategoryBadge category={move.category} />
        {move.missed_tactic && <CategoryBadge category="missed_tactic" />}
        <span className="text-[12px] font-semibold">{label}</span>
        <span className="tabular ml-auto text-[11px] text-ink-2" title="Evaluation before and after the move, from White's side">
          {move.eval_before_text} → {move.eval_after_text}
        </span>
      </div>
      {c ? (
        <>
          <p className="mt-1.5 text-[13px] font-semibold leading-snug" data-testid="coach-headline">
            {c.headline}
          </p>
          <ul className="mt-1 space-y-1 text-[12.5px] leading-relaxed text-ink">
            {c.details.map((d, i) => (
              <li key={i}>{d}</li>
            ))}
          </ul>
        </>
      ) : (
        <p className="mt-1.5 text-[12px] text-ink-2">
          {move.best_san && move.best_san !== move.san ? `Engine preferred ${move.best_san} (${move.best_eval_text}).` : "Engine's choice."} Review the game again for a full comment.
        </p>
      )}
      {onJump && move.ply > 1 && (
        <button type="button" className="mt-1 text-[11px] text-ink-3 underline hover:text-ink-2" onClick={() => onJump(move.ply - 1)}>
          See the position before this move
        </button>
      )}
    </div>
  );
}

/** Accuracy and grade counts for both players, as a table (identity carried by text, not colour). */
export function GradeTable({ review, white, black }: { review: Review; white: string; black: string }) {
  const s = review.summary;
  const count = (side: "white" | "black", c: MoveCategory | "missed_tactic") => s[side].counts[c] ?? 0;
  const rows = GRADE_ROWS.filter((c) => count("white", c) + count("black", c) > 0);
  return (
    <table className="w-full text-[12px]" data-testid="grade-table">
      <caption className="sr-only">Accuracy and move grades for each player</caption>
      <thead>
        <tr className="text-ink-2">
          <th className="py-1 text-left font-medium">
            <span className="sr-only">Grade</span>
          </th>
          <th className="max-w-[120px] truncate py-1 text-right font-medium" title={white}>
            {white}
          </th>
          <th className="max-w-[120px] truncate py-1 text-right font-medium" title={black}>
            {black}
          </th>
        </tr>
      </thead>
      <tbody className="tabular">
        <tr className="border-t border-line">
          <th scope="row" className="py-1.5 text-left font-medium text-ink-2">
            Accuracy
          </th>
          <td className="py-1.5 text-right text-[17px] font-semibold">{s.white.accuracy !== null ? s.white.accuracy.toFixed(1) : "-"}</td>
          <td className="py-1.5 text-right text-[17px] font-semibold">{s.black.accuracy !== null ? s.black.accuracy.toFixed(1) : "-"}</td>
        </tr>
        {rows.map((c) => (
          <tr key={c} className="border-t border-line">
            <th scope="row" className="py-0.5 text-left font-normal">
              <CategoryBadge category={c} />
            </th>
            <td className={cx("py-0.5 text-right", count("white", c) ? "text-ink" : "text-ink-3")}>{count("white", c)}</td>
            <td className={cx("py-0.5 text-right", count("black", c) ? "text-ink" : "text-ink-3")}>{count("black", c)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
