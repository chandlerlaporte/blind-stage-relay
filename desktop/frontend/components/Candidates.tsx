/** Best move card and the ranked candidate list (Multi-PV). */
import { Swords, Target, Zap } from "lucide-react";

import { evalTone, numberLine } from "../lib/chess";
import type { Analysis, Candidate, CandidateLine } from "../services/types";
import { Badge, cx } from "./ui";

export const RANK_COLORS = ["#53c556", "#338ced", "#9aa0a6"];

function EvalText({ text, pov, className }: { text: string; pov: "white" | "black"; className?: string }) {
  const tone = evalTone(text, pov);
  return <span className={cx("font-semibold tabular", tone === "good" ? "text-good" : tone === "bad" ? "text-bad" : "text-ink", className)}>{text}</span>;
}

function motifsOf(line: CandidateLine | undefined): string[] {
  if (!line) return [];
  const out = new Set<string>();
  line.plies.slice(0, 4).forEach((p) => p.motifs.forEach((m) => out.add(m.type.replace(/_/g, " "))));
  return [...out].slice(0, 4);
}

export function BestMoveCard({ analysis }: { analysis: Analysis }) {
  const best = analysis.engine.candidates[0];
  const side = analysis.engine.side_to_move;
  if (!best) {
    return (
      <div className="rounded-lg border border-line bg-panel-2 px-3 py-3 text-xs text-ink-2">
        {analysis.game_state.is_checkmate ? "Checkmate." : analysis.game_state.is_stalemate ? "Stalemate." : "No legal moves."}
      </div>
    );
  }
  const line = analysis.tactics.candidate_lines.find((l) => l.san === best.san);
  return (
    <div className="rounded-lg border border-good-fill/30 bg-gradient-to-b from-good-fill/10 to-transparent px-3 py-2.5" data-testid="best-move">
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-2">Best move</span>
          <span className="text-2xl font-semibold tracking-tight text-ink">{best.san}</span>
          <span className="font-mono text-[11px] text-ink-3">{best.uci}</span>
        </div>
        <div className="text-right">
          <div className="text-lg leading-none">
            <EvalText text={best.eval_text} pov={side} />
          </div>
          <div className="mt-0.5 text-[10px] text-ink-3">for {side}</div>
        </div>
      </div>
      <div className="mt-1.5 font-mono text-[11.5px] leading-relaxed text-ink-2">{numberLine(analysis.fen, best.pv_san.slice(0, 10))}</div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-3">
        <span className="tabular">depth {analysis.engine.depth}</span>
        <span>·</span>
        <span className="tabular">{(analysis.engine.time_ms / 1000).toFixed(1)} s</span>
        <span>·</span>
        <span className="tabular">{best.win_probability.toFixed(0)}% win chance</span>
        {analysis.cached && <Badge>cached</Badge>}
        {motifsOf(line).map((m) => (
          <Badge key={m} tone="gold">
            <Zap size={10} aria-hidden />
            {m}
          </Badge>
        ))}
      </div>
    </div>
  );
}

export function CandidateRow({ c, best, side, fen, onHover }: { c: Candidate; best: Candidate; side: "white" | "black"; fen: string; onHover?: (c: Candidate | null) => void }) {
  const loss = Math.max(0, best.win_probability - c.win_probability);
  return (
    <li
      className="group flex items-start gap-2 rounded-md px-2 py-1.5 hover:bg-white/4"
      onMouseEnter={() => onHover?.(c)}
      onMouseLeave={() => onHover?.(null)}
      data-testid={`candidate-${c.rank}`}
    >
      <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full" style={{ background: RANK_COLORS[c.rank - 1] ?? "#6b7177" }} aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className="font-semibold">
            {c.rank}. {c.san} <span className="ml-1 font-mono text-[10.5px] font-normal text-ink-3">{c.uci}</span>
          </span>
          <span className="flex items-baseline gap-2 text-xs">
            {c.rank > 1 && <span className="text-ink-3 tabular">−{loss.toFixed(1)}%</span>}
            <EvalText text={c.eval_text} pov={side} />
          </span>
        </div>
        <div className="truncate font-mono text-[11px] text-ink-3 group-hover:whitespace-normal">{numberLine(fen, c.pv_san.slice(0, 8))}</div>
      </div>
    </li>
  );
}

export function CandidateList({ analysis, onHover }: { analysis: Analysis; onHover?: (c: Candidate | null) => void }) {
  const cands = analysis.engine.candidates;
  if (!cands.length) return null;
  return (
    <ul className="space-y-0.5">
      {cands.map((c) => (
        <CandidateRow key={c.uci} c={c} best={cands[0]} side={analysis.engine.side_to_move} fen={analysis.fen} onHover={onHover} />
      ))}
    </ul>
  );
}

export function ThreatNote({ analysis }: { analysis: Analysis }) {
  const t = analysis.tactics.threat;
  if (!t || !t.significant) return null;
  return (
    <div className="flex items-start gap-2 rounded-md border border-bad-fill/30 bg-bad-fill/8 px-2.5 py-2 text-xs" data-testid="threat">
      {t.mate_threat ? <Target size={14} className="mt-0.5 text-bad" aria-hidden /> : <Swords size={14} className="mt-0.5 text-bad" aria-hidden />}
      <div>
        <span className="font-semibold text-ink">Threat: {t.move_san}</span>
        <span className="text-ink-2"> - {t.explanation}</span>
      </div>
    </div>
  );
}
