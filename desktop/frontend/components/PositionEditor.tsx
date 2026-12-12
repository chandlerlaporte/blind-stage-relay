/** Manual FEN entry and click-to-place position editor. Validation is done by python-chess in the backend. */
import { Eraser, FlipVertical2, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { GLYPH, gridToPlacement, parsePlacement, START_FEN, squareCoords } from "../lib/chess";
import type { Api } from "../services/api";
import type { ValidateResult } from "../services/types";
import { Board } from "./Board";
import { Button, cx, IconButton, inputCls } from "./ui";

const PALETTE = ["K", "Q", "R", "B", "N", "P", "k", "q", "r", "b", "n", "p"];

interface Props {
  api: Api | null;
  initialFen?: string;
  uncertain?: string[];
  confirmLabel?: string;
  onConfirm: (fen: string) => void;
  onCancel?: () => void;
}

export function PositionEditor({ api, initialFen = START_FEN, uncertain = [], confirmLabel = "Analyze", onConfirm, onCancel }: Props) {
  const [fen, setFen] = useState(initialFen);
  const [text, setText] = useState(initialFen);
  const [tool, setTool] = useState<string | null>(null);
  const [orientation, setOrientation] = useState<"white" | "black">("white");
  const [validation, setValidation] = useState<ValidateResult | null>(null);
  const [checking, setChecking] = useState(false);

  const parts = fen.split(/\s+/);
  const side = parts[1] === "b" ? "black" : "white";

  useEffect(() => {
    if (!api) return;
    let alive = true;
    setChecking(true);
    const t = setTimeout(() => {
      api
        .validate(fen)
        .then((v) => alive && setValidation(v))
        .catch(() => alive && setValidation(null))
        .finally(() => alive && setChecking(false));
    }, 200);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [api, fen]);

  const setPlacement = (placement: string, sideToMove = side) => {
    const castling = parts[2] ?? "-";
    const next = `${placement} ${sideToMove === "white" ? "w" : "b"} ${castling === "" ? "-" : castling} - 0 ${parts[5] ?? 1}`;
    setFen(next);
    setText(next);
  };

  const onSquare = (sq: string) => {
    const grid = parsePlacement(fen);
    const { file, row } = squareCoords(sq);
    grid[row][file] = tool === "erase" ? null : tool ?? null;
    if (tool === null) return;
    setPlacement(gridToPlacement(grid));
  };

  const applyText = () => {
    const t = text.trim();
    if (t) setFen(t.split(/\s+/).length === 1 ? `${t} w - - 0 1` : t);
  };

  const errors = validation && !validation.valid ? validation.errors : [];
  const repaired = validation?.repaired ? validation.warnings : [];
  const finalFen = useMemo(() => (validation?.valid && validation.fen ? validation.fen : null), [validation]);

  return (
    <div className="space-y-2.5" data-testid="position-editor">
      <div className="flex gap-2">
        <div className="w-[230px] shrink-0">
          <Board fen={fen} orientation={orientation} uncertain={uncertain} onSquareClick={onSquare} className="w-full rounded-md" />
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="grid grid-cols-6 gap-1" role="toolbar" aria-label="Pieces">
            {PALETTE.map((p) => (
              <button
                key={p}
                type="button"
                aria-label={`Place ${p === p.toUpperCase() ? "white" : "black"} ${p}`}
                aria-pressed={tool === p}
                onClick={() => setTool(tool === p ? null : p)}
                className={cx("flex h-8 items-center justify-center rounded border text-[22px] leading-none", tool === p ? "border-series bg-series/20" : "border-line bg-panel-3 hover:bg-white/8")}
                style={{ fontFamily: "ChessGlyphs, sans-serif", color: p === p.toUpperCase() ? "#f7f5f0" : "#111", WebkitTextStroke: p === p.toUpperCase() ? "0.6px #111" : "0.6px #ddd" }}
              >
                {GLYPH[p.toLowerCase()]}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap gap-1">
            <IconButton label="Eraser" onClick={() => setTool(tool === "erase" ? null : "erase")} className={tool === "erase" ? "bg-series/25 text-ink" : ""}>
              <Eraser size={14} />
            </IconButton>
            <IconButton label="Starting position" onClick={() => setPlacement(START_FEN.split(" ")[0], "white")}>
              <RotateCcw size={14} />
            </IconButton>
            <IconButton label="Clear board" onClick={() => setPlacement("8/8/8/8/8/8/8/8")}>
              <Trash2 size={14} />
            </IconButton>
            <IconButton label="Flip board" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>
              <FlipVertical2 size={14} />
            </IconButton>
          </div>
          <div className="flex items-center gap-1 text-xs" role="radiogroup" aria-label="Side to move">
            <span className="text-ink-2">To move:</span>
            {(["white", "black"] as const).map((s) => (
              <button
                key={s}
                type="button"
                role="radio"
                aria-checked={side === s}
                onClick={() => setPlacement(parts[0], s)}
                className={cx("rounded border px-2 py-0.5 capitalize", side === s ? "border-series bg-series/20 text-ink" : "border-line text-ink-2 hover:text-ink")}
              >
                {s}
              </button>
            ))}
          </div>
          <div className="text-[11px] leading-snug text-ink-3">Select a piece, then click squares. Castling rights that do not fit the board are removed automatically.</div>
        </div>
      </div>
      <div className="flex gap-1.5">
        <input
          aria-label="FEN"
          className={cx(inputCls, "min-w-0 flex-1 font-mono text-[11.5px]")}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && applyText()}
          onBlur={applyText}
          spellCheck={false}
          maxLength={100}
        />
      </div>
      <div className="min-h-[18px] text-[11.5px]" aria-live="polite">
        {checking ? (
          <span className="text-ink-3">Checking position...</span>
        ) : errors.length ? (
          <span className="text-bad">{errors.map((e) => e.message).join(" ")}</span>
        ) : validation?.valid ? (
          <span className="text-good">
            Legal position{validation.game_state?.is_checkmate ? " (checkmate)" : validation.game_state?.is_stalemate ? " (stalemate)" : ""}.
            {repaired.length > 0 && <span className="text-ink-3"> {repaired.map((w) => w.message).join(" ")}</span>}
            {validation.opening && <span className="text-ink-2"> {validation.opening.eco} {validation.opening.name}</span>}
          </span>
        ) : null}
      </div>
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button variant="primary" disabled={!finalFen} onClick={() => finalFen && onConfirm(finalFen)}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  );
}
