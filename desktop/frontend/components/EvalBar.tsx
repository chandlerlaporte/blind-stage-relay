/** Vertical evaluation meter: White's winning chances fill from White's side of the board. */
import { whiteWin } from "../lib/chess";
import { cx } from "./ui";

interface Props {
  whiteCp: number | null;
  whiteMate: number | null;
  text: string;
  orientation?: "white" | "black";
  pending?: boolean;
  className?: string;
}

export function EvalBar({ whiteCp, whiteMate, text, orientation = "white", pending, className }: Props) {
  const pct = whiteWin(whiteCp, whiteMate);
  const whiteAtBottom = orientation === "white";
  const whiteLeads = pct >= 50;
  const empty = whiteCp === null && whiteMate === null;
  return (
    <div
      className={cx("relative w-3.5 overflow-hidden rounded-sm border border-line bg-[#2a2c30]", pending && "opacity-60", className)}
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      aria-label={empty ? "No evaluation" : `Evaluation ${text}; White winning chances ${Math.round(pct)} percent`}
      title={empty ? "No evaluation" : `${text} (White ${pct.toFixed(0)}%)`}
    >
      {!empty && <div
        className="absolute inset-x-0 bg-[#ece9e2] transition-all duration-500 ease-out"
        style={whiteAtBottom ? { bottom: 0, height: `${pct}%` } : { top: 0, height: `${pct}%` }}
      />}
      <div className="absolute inset-x-0 top-1/2 h-px bg-[#c2c2c2]/50" />
      {!empty && <span
        className={cx(
          "absolute inset-x-0 text-center text-[9px] font-bold tracking-tight leading-none tabular",
          whiteLeads === whiteAtBottom ? "bottom-1" : "top-1",
          whiteLeads ? "text-[#1d1d1f]" : "text-[#ece9e2]",
        )}
      >
        {text.replace("+", "").replace(/^(-?)#/, "$1M")}
      </span>}
    </div>
  );
}
