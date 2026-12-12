/** Grandmaster-style explanation (sections A-G). Engine facts stay the source of truth. */
import { AlertTriangle, Bot, FileText, Sparkles } from "lucide-react";
import { ReactNode } from "react";

import type { ExplanationResult } from "../services/types";
import { Badge, Button, Spinner } from "./ui";

function Section({ letter, title, children }: { letter: string; title: string; children: ReactNode }) {
  return (
    <div className="flex gap-2.5">
      <span className="mt-px flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded bg-white/6 text-[10px] font-bold text-ink-2">{letter}</span>
      <div className="min-w-0 flex-1">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-2">{title}</div>
        <div className="mt-0.5 text-[12.5px] leading-relaxed text-ink">{children}</div>
      </div>
    </div>
  );
}

interface Props {
  result: ExplanationResult | null;
  loading: boolean;
  available: boolean;
  unavailableReason?: string;
  onExplain: (offline?: boolean) => void;
  disabled?: boolean;
}

export function ExplanationPanel({ result, loading, available, unavailableReason, onExplain, disabled }: Props) {
  if (!result) {
    return (
      <div className="flex flex-col items-start gap-2 rounded-lg border border-line bg-panel-2/70 px-3 py-3">
        <div className="text-xs text-ink-2">
          {available
            ? "Ask Claude to explain the engine's ideas in plain language. Stockfish's moves and evaluations are passed as facts; the explanation is checked against them."
            : `${unavailableReason ?? "Claude is not configured."} You can still get an offline summary built only from the engine output.`}
        </div>
        <div className="flex gap-2">
          {available && (
            <Button variant="primary" size="sm" onClick={() => onExplain(false)} disabled={loading || disabled}>
              {loading ? <Spinner /> : <Sparkles size={13} aria-hidden />} Explain with Claude
            </Button>
          )}
          <Button size="sm" onClick={() => onExplain(true)} disabled={loading || disabled}>
            <FileText size={13} aria-hidden /> Offline summary
          </Button>
        </div>
      </div>
    );
  }
  const e = result.explanation;
  return (
    <div className="space-y-3 rounded-lg border border-line bg-panel-2/70 px-3 py-3 fade-in" data-testid="explanation">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs">
          {result.generator === "claude" ? <Bot size={14} className="text-series" aria-hidden /> : <FileText size={14} className="text-ink-2" aria-hidden />}
          <span className="font-medium">{result.generator === "claude" ? `Claude (${result.model ?? "model"})` : "Offline summary"}</span>
          {result.cached && <Badge>cached</Badge>}
          {result.status === "unverified" && <Badge tone="warn">partly unverified</Badge>}
          <Badge tone={e.confidence === "high" ? "good" : e.confidence === "low" ? "warn" : "neutral"}>confidence {e.confidence}</Badge>
        </div>
        {loading && <Spinner />}
      </div>
      {result.status === "fallback" && result.fallback_message && result.fallback_reason !== "offline_requested" && (
        <div className="flex items-start gap-1.5 text-[11px] text-ink-3">
          <AlertTriangle size={12} className="mt-0.5 text-warn" aria-hidden /> {result.fallback_message} Showing the offline summary instead.
        </div>
      )}
      <p className="text-[12.5px] leading-relaxed text-ink">{e.summary}</p>
      <Section letter="A" title={`Best move: ${e.best_move.san}`}>{e.best_move.why_best}</Section>
      <Section letter="B" title="Strategic purpose">{e.strategic_purpose}</Section>
      <Section letter="C" title="Tactical ideas">
        {e.tactical_ideas.length ? (
          <ul className="list-disc space-y-0.5 pl-4">
            {e.tactical_ideas.map((t, i) => (
              <li key={i}>
                <span className="font-medium text-gold">{t.motif.replace(/_/g, " ")}</span>: {t.description}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-ink-2">No forcing tactics in the main line.</span>
        )}
      </Section>
      <Section letter="D" title={`Expected reply${e.opponent_response.san ? `: ${e.opponent_response.san}` : ""}`}>{e.opponent_response.explanation}</Section>
      <Section letter="E" title="Alternatives">
        {e.alternatives.length ? (
          <ul className="space-y-1">
            {e.alternatives.map((a) => (
              <li key={a.san}>
                <span className="font-semibold">{a.san}</span> <span className="text-ink-2">({a.assessment})</span> - {a.compared_to_best}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-ink-2">The engine found no close alternatives.</span>
        )}
      </Section>
      <Section letter="F" title="Long-term plan">{e.long_term_plan}</Section>
      <Section letter="G" title="Weaknesses and mistakes to avoid">
        {e.weaknesses.length ? (
          <ul className="list-disc space-y-0.5 pl-4">
            {e.weaknesses.map((w, i) => (
              <li key={i}>
                <span className="capitalize text-ink-2">{w.side}:</span> {w.description}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-ink-2">No clear structural weaknesses noted.</span>
        )}
      </Section>
      {(e.uncertainty_notes.length > 0 || (result.validation.unverified_moves?.length ?? 0) > 0) && (
        <div className="rounded-md bg-white/3 px-2.5 py-2 text-[11px] leading-relaxed text-ink-3">
          {e.uncertainty_notes.map((n, i) => (
            <div key={i}>• {n}</div>
          ))}
          {!!result.validation.unverified_moves?.length && <div>• Moves not found in the engine lines: {result.validation.unverified_moves.join(", ")}</div>}
        </div>
      )}
      <div className="flex gap-2">
        {available && result.generator !== "claude" && (
          <Button size="sm" variant="primary" onClick={() => onExplain(false)} disabled={loading || disabled}>
            <Sparkles size={13} aria-hidden /> Explain with Claude
          </Button>
        )}
      </div>
    </div>
  );
}
