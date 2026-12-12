/** Live Analysis: source controls, board with engine arrows, best move, candidates and the explanation. */
import { Gauge, RefreshCw, ScanLine } from "lucide-react";
import { useMemo, useState } from "react";

import { Arrow, Board } from "../../components/Board";
import { BestMoveCard, CandidateList, RANK_COLORS, ThreatNote } from "../../components/Candidates";
import { EvalBar } from "../../components/EvalBar";
import { ExplanationPanel } from "../../components/ExplanationPanel";
import { ContextChip, SafetyBanner } from "../../components/SafetyBanner";
import { SourceBar } from "../../components/SourceBar";
import { Badge, Button, cx, Empty, Spinner } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import { sideToMove, uciSquares } from "../../lib/chess";
import type { Candidate } from "../../services/types";

const SOURCE_LABEL: Record<string, string> = { manual: "Manual", pgn: "PGN", offline: "Offline", screen: "Screen", image: "Image", demo: "Demo" };

export function LiveTab({ onEdit }: { onEdit: () => void }) {
  const app = useApp();
  const { analysis, position, blocked, locked, status } = app;
  const [hover, setHover] = useState<Candidate | null>(null);
  const [capturing, setCapturing] = useState(false);

  const fen = analysis?.fen ?? position?.fen ?? null;
  const orientation = position?.recognition?.orientation ?? (fen ? sideToMove(fen) : "white");
  const showRecs = !!analysis && !locked && !blocked;

  const arrows = useMemo<Arrow[]>(() => {
    if (!showRecs || !analysis) return [];
    const out: Arrow[] = [];
    analysis.engine.candidates.slice(0, 3).forEach((c, i) => {
      const sq = uciSquares(c.uci);
      if (!sq) return;
      const dim = hover && hover.uci !== c.uci;
      out.unshift({ ...sq, color: RANK_COLORS[i], width: i === 0 ? 1 : 0.75, opacity: dim ? 0.25 : i === 0 ? 0.9 : 0.7, label: String(i + 1) });
    });
    const t = analysis.tactics.threat;
    if (t?.significant) {
      const sq = uciSquares(t.move_uci);
      if (sq) out.unshift({ ...sq, color: "#eb6263", dashed: true, width: 0.6, opacity: 0.7 });
    }
    return out;
  }, [analysis, hover, showRecs]);

  const lastMove = position?.recognition?.last_move ? uciSquares(position.recognition.last_move.uci) : null;
  const highlights = lastMove ? [lastMove.from, lastMove.to].map((s) => ({ square: s, color: "rgba(224,179,65,0.35)" })) : [];
  const ev = analysis?.engine.evaluation;

  const capture = async () => {
    setCapturing(true);
    try {
      await app.captureOnce();
    } finally {
      setCapturing(false);
    }
  };

  return (
    <div className="space-y-2.5">
      <SafetyBanner decision={blocked} locked={locked} lockoutRemaining={status?.safety.lockout_remaining_s} />
      <SourceBar
        watch={app.watch}
        busy={capturing}
        onSelectRegion={() => void app.selectRegion()}
        onCapture={() => void capture()}
        onToggleWatch={() => void (app.watch?.running ? app.stopWatch() : app.startWatch())}
        onImage={(d) => void app.recognizeImage(d)}
        onEdit={onEdit}
        onError={app.reportError}
      />
      {fen ? (
        <>
          <div className="flex gap-2">
            <EvalBar whiteCp={showRecs ? ev?.white_cp ?? null : null} whiteMate={showRecs ? ev?.white_mate ?? null : null} text={showRecs ? ev?.text ?? "" : ""} orientation={orientation} pending={app.analyzing} className="w-[20px]" />
            <div className="min-w-0 flex-1">
              <Board fen={fen} orientation={orientation} arrows={arrows} highlights={highlights} uncertain={position?.recognition?.low_confidence_squares ?? []} className="w-full rounded-md" label="Current position" />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-2">
            {position && <Badge>{SOURCE_LABEL[position.source] ?? position.source}</Badge>}
            <span>{sideToMove(fen) === "white" ? "White" : "Black"} to move</span>
            {position?.recognition && <span className="tabular">· read {Math.round(position.recognition.confidence * 100)}%</span>}
            {app.watch?.running && (
              <span className="flex items-center gap-1 text-series">
                <ScanLine size={12} aria-hidden /> following board
              </span>
            )}
            <ContextChip ctx={app.screenContext} />
            {analysis?.opening && (
              <span className="truncate text-ink-2" title={analysis.opening.line}>
                · {analysis.opening.eco} {analysis.opening.name}
              </span>
            )}
          </div>
        </>
      ) : (
        <Empty icon={<Gauge size={22} aria-hidden />} title="No position yet">
          Select the board area on screen and capture it, upload a screenshot, or enter a FEN. Recommendations are only available for analysis boards, finished games, offline practice and positions you enter.
        </Empty>
      )}

      {app.analyzing && !analysis && (
        <div className="flex items-center gap-2 rounded-lg border border-line bg-panel-2/70 px-3 py-2 text-xs text-ink-2" aria-live="polite">
          <Spinner /> Analyzing{app.progress ? ` · depth ${app.progress.depth}` : ""}
          {app.progress?.evalText ? ` · ${app.progress.evalText}` : ""}
        </div>
      )}

      {showRecs && analysis && (
        <>
          <BestMoveCard analysis={analysis} />
          <ThreatNote analysis={analysis} />
          <CandidateList analysis={analysis} onHover={setHover} />
          <div className="flex items-center justify-between text-[11px] text-ink-3">
            <span className="tabular">
              {analysis.engine.engine} · depth {analysis.engine.depth} · {(analysis.engine.time_ms / 1000).toFixed(1)}s{analysis.cached ? " · cached" : ""}
            </span>
            <div className="flex gap-1">
              {(["quick", "balanced", "deep"] as const).map((p) => (
                <Button key={p} size="sm" variant={analysis.config.preset === p ? "subtle" : "ghost"} onClick={() => void app.reanalyze(p)} disabled={app.analyzing} className="capitalize">
                  {p === analysis.config.preset && app.analyzing ? <RefreshCw size={11} className="animate-spin" aria-hidden /> : null}
                  {p}
                </Button>
              ))}
            </div>
          </div>
          <ExplanationPanel
            result={app.explanation}
            loading={app.explaining}
            available={!!status?.ai.available}
            unavailableReason={status?.ai.message ?? undefined}
            onExplain={(offline) => void app.explain(offline)}
          />
        </>
      )}
      {analysis?.game_state.is_game_over && (
        <div className={cx("rounded-md border border-line px-3 py-2 text-xs text-ink-2")}>Game over: {analysis.game_state.termination?.replace(/_/g, " ") ?? "no legal moves"} ({analysis.game_state.result}).</div>
      )}
    </div>
  );
}

