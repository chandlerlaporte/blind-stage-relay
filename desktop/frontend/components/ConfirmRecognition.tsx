/** Shown when recognition is uncertain or from an uploaded image: the user checks and fixes the position first. */
import { AlertTriangle } from "lucide-react";

import type { Api } from "../services/api";
import type { CaptureResult } from "../services/types";
import { Modal } from "./Modal";
import { PositionEditor } from "./PositionEditor";
import { Badge } from "./ui";

export function ConfirmRecognition({ pending, api, onConfirm, onCancel }: { pending: CaptureResult; api: Api | null; onConfirm: (fen: string) => void; onCancel: () => void }) {
  const r = pending.recognition;
  const pct = Math.round(r.confidence * 100);
  const issues = [...r.validation.errors.map((e) => e.message), ...r.warnings, ...r.repairs];
  return (
    <Modal title="Check the recognized position" onClose={onCancel} wide>
      <div className="mb-2.5 flex flex-wrap items-center gap-1.5 text-xs">
        <Badge tone={pct >= 85 ? "good" : pct >= 65 ? "warn" : "bad"}>confidence {pct}%</Badge>
        <Badge>orientation: {r.orientation} ({r.orientation_source})</Badge>
        <Badge>to move: {r.side_to_move} ({r.turn_source.replace(/_/g, " ")})</Badge>
        {r.low_confidence_squares.length > 0 && <Badge tone="gold">{r.low_confidence_squares.length} uncertain squares</Badge>}
      </div>
      {issues.length > 0 && (
        <div className="mb-2.5 space-y-0.5 rounded-md border border-warn/25 bg-warn/8 px-2.5 py-1.5 text-[11.5px] text-ink-2">
          {issues.slice(0, 5).map((m, i) => (
            <div key={i} className="flex gap-1.5">
              <AlertTriangle size={12} className="mt-0.5 shrink-0 text-warn" aria-hidden /> {m}
            </div>
          ))}
        </div>
      )}
      <p className="mb-2 text-[11.5px] text-ink-3">
        Squares outlined in gold were hard to read. Fix any wrong pieces and the side to move, then confirm. Side to move cannot always be read from a still image.
      </p>
      <PositionEditor api={api} initialFen={r.validation.fen ?? r.fen} uncertain={r.low_confidence_squares} confirmLabel="Confirm and analyze" onConfirm={onConfirm} onCancel={onCancel} />
    </Modal>
  );
}
