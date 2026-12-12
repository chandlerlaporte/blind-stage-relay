/** Move Comparison: the engine's top three moves side by side, each with its line and resulting position. */
import { Board } from "../../components/Board";
import { RANK_COLORS } from "../../components/Candidates";
import { Badge, Empty } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import { numberLine, uciSquares } from "../../lib/chess";
import type { Analysis } from "../../services/types";

const MOTIF_LABEL: Record<string, string> = {
  check: "check",
  capture: "capture",
  fork: "fork",
  pin: "pin",
  skewer: "skewer",
  discovered_attack: "discovered attack",
  promotion: "promotion",
  mate: "mate",
  hanging: "wins loose piece",
};

export function CompareView({ analysis, details }: { analysis: Analysis; details?: { san: string; strategic_purpose: string; tactical_consequences: string; advantages: string[]; disadvantages: string[] }[] }) {
  const best = analysis.engine.candidates[0];
  return (
    <div className="space-y-2.5" data-testid="compare">
      {analysis.engine.candidates.slice(0, 3).map((c, i) => {
        const line = analysis.tactics.candidate_lines.find((l) => l.san === c.san);
        const motifs = Array.from(new Set(line?.plies.flatMap((p) => p.motifs.map((m) => MOTIF_LABEL[m.type] ?? m.type.replace(/_/g, " "))) ?? []));
        const d = details?.find((x) => x.san === c.san);
        const loss = Math.max(0, best.win_probability - c.win_probability); // percentage points
        const sq = uciSquares(c.uci);
        return (
          <div key={c.uci} className="rounded-lg border border-line bg-panel-2/70 p-2.5">
            <div className="flex items-start gap-2.5">
              <div className="w-[118px] shrink-0">
                <Board fen={line?.final_fen ?? analysis.fen} orientation={analysis.engine.side_to_move} className="w-full rounded" label={`Position after the ${c.san} line`} />
                <div className="mt-0.5 text-center text-[10px] text-ink-3">after {Math.min(c.pv_san.length, line?.plies.length ?? 0) || 1} plies</div>
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-1.5">
                  <span className="flex h-4.5 w-4.5 items-center justify-center rounded-full text-[10px] font-bold text-[#0e1012]" style={{ background: RANK_COLORS[i] }}>
                    {i + 1}
                  </span>
                  <span className="text-[15px] font-semibold">{c.san}</span>
                  <span className="tabular text-[12px] text-ink-2">{c.eval_text}</span>
                  {i > 0 && <span className="tabular text-[11px] text-ink-3">−{loss.toFixed(1)}% win chance</span>}
                </div>
                <div className="text-[11px] text-ink-3">{sq ? `${sq.from} → ${sq.to}` : c.uci} · depth {c.depth}</div>
                <div className="text-[11.5px] leading-snug text-ink-2">{numberLine(analysis.fen, c.pv_san.slice(0, 10))}</div>
                {motifs.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {motifs.map((m) => (
                      <Badge key={m} tone="gold">
                        {m}
                      </Badge>
                    ))}
                  </div>
                )}
                {line && line.material_swing_for_side_to_move !== 0 && (
                  <div className="text-[11px] text-ink-2">Material along this line: {line.material_swing_for_side_to_move > 0 ? "+" : ""}{line.material_swing_for_side_to_move} for the side to move</div>
                )}
              </div>
            </div>
            {d && (
              <div className="mt-2 space-y-1 border-t border-line pt-2 text-[11.5px] leading-snug">
                <div>{d.strategic_purpose}</div>
                {d.tactical_consequences && <div className="text-ink-2">{d.tactical_consequences}</div>}
                <div className="grid grid-cols-2 gap-2">
                  <ul className="space-y-0.5">
                    {d.advantages.map((a, k) => (
                      <li key={k} className="text-good">+ <span className="text-ink">{a}</span></li>
                    ))}
                  </ul>
                  <ul className="space-y-0.5">
                    {d.disadvantages.map((a, k) => (
                      <li key={k} className="text-bad">− <span className="text-ink">{a}</span></li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </div>
        );
      })}
      {analysis.engine.candidates.length < 2 && <div className="text-[12px] text-ink-2">Only one legal or reasonable move was found in this position.</div>}
      {!details && <div className="text-[11px] text-ink-3">Ask for an explanation on the Live tab to add strategic notes for each move.</div>}
    </div>
  );
}

export function CompareTab() {
  const { analysis, explanation, locked, blocked } = useApp();
  if (!analysis || locked || blocked) return <Empty title="Nothing to compare">Analyze a position on the Live tab first.</Empty>;
  return <CompareView analysis={analysis} details={explanation?.explanation.candidate_details} />;
}
