/** Explains why engine recommendations are off (fail-closed fair-play policy). */
import { ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";

import type { ContextVerdict, SafetyDecision } from "../services/types";

export function SafetyBanner({ decision, locked, lockoutRemaining }: { decision: SafetyDecision | null; locked: boolean; lockoutRemaining?: number }) {
  if (!decision && !locked) return null;
  const live = locked || decision?.reason_code === "live_game_lockout";
  const ctx = (decision?.context ?? null) as ContextVerdict | null;
  const Icon = live ? ShieldAlert : ShieldQuestion;
  return (
    <div role="alert" className={`fade-in flex gap-2.5 rounded-lg border px-3 py-2.5 ${live ? "border-bad-fill/40 bg-bad-fill/10" : "border-warn/30 bg-warn/8"}`} data-testid="safety-banner">
      <Icon size={18} className={`mt-0.5 shrink-0 ${live ? "text-bad" : "text-warn"}`} aria-hidden />
      <div className="min-w-0 text-xs leading-relaxed">
        <div className="font-semibold text-ink">{live ? "Engine assistance disabled: live game detected" : "Engine recommendations are off for this position"}</div>
        <div className="text-ink-2">
          {live
            ? "ChessVision AI does not give move assistance during online games, rated or casual. Recognition keeps working; recommendations return when no live game has been visible for two minutes."
            : decision?.message}
        </div>
        {ctx?.title && <div className="mt-1 truncate text-ink-3">Window: {ctx.title}</div>}
        {live && !!lockoutRemaining && lockoutRemaining > 0 && <div className="mt-1 text-ink-3 tabular">Re-check in about {Math.ceil(lockoutRemaining)} s.</div>}
        {!live && decision?.reason_code === "screen_context_unverified" && (
          <div className="mt-1 text-ink-3">Allowed sources: analysis boards, game review pages, offline apps, images, PGN and manual entry.</div>
        )}
      </div>
    </div>
  );
}

export function ContextChip({ ctx }: { ctx: ContextVerdict | null }) {
  if (!ctx) return null;
  const ok = ctx.allowed;
  const label = { analysis: "Analysis page", offline: "Offline source", active_game: "Live game", unknown: "Unverified window" }[ctx.kind];
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] ${ok ? "text-good" : ctx.kind === "active_game" ? "text-bad" : "text-warn"}`} title={ctx.message}>
      {ok ? <ShieldCheck size={12} aria-hidden /> : <ShieldAlert size={12} aria-hidden />}
      {label}
    </span>
  );
}
