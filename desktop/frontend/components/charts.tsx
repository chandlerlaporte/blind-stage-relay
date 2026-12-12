/** Statistics visuals: stat tiles, a single-series bar list and a trend line, each with a table fallback. */
import { useRef, useState } from "react";

import { cx } from "./ui";

export function StatTile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-line bg-panel-2/70 px-3 py-2">
      <div className="text-[10.5px] uppercase tracking-wider text-ink-3">{label}</div>
      <div className="tabular mt-0.5 text-[20px] font-semibold leading-tight text-ink">{value}</div>
      {sub && <div className="text-[11px] text-ink-2">{sub}</div>}
    </div>
  );
}

/** Horizontal bars, one hue, value at the tip. */
export function BarList({ items, unit = "", label }: { items: { label: string; value: number; hint?: string }[]; unit?: string; label: string }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-1.5" aria-label={label}>
      {items.map((i) => (
        <li key={i.label} className="text-[11.5px]" title={i.hint}>
          <div className="mb-0.5 flex justify-between gap-2 text-ink-2">
            <span className="truncate">{i.label}</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="h-2.5 flex-1 rounded-r bg-white/4">
              <div className="h-full rounded-r-[4px] bg-series" style={{ width: `${(i.value / max) * 100}%` }} />
            </div>
            <span className="tabular w-10 text-right text-ink">
              {Number.isInteger(i.value) ? i.value : i.value.toFixed(1)}
              {unit}
            </span>
          </div>
        </li>
      ))}
    </ul>
  );
}

export interface TrendPoint { label: string; value: number | null; avg: number | null; date: string | null }

/** Accuracy per analyzed game (series 1) and its moving average (series 2). */
export function TrendChart({ points, height = 120 }: { points: TrendPoint[]; height?: number }) {
  const W = 400;
  const H = height;
  const pad = { l: 26, r: 6, t: 8, b: 14 };
  const vals = points.flatMap((p) => [p.value, p.avg]).filter((v): v is number => v !== null);
  const lo = Math.max(0, Math.floor((Math.min(...vals, 100) - 5) / 10) * 10);
  const hi = 100;
  const n = Math.max(1, points.length - 1);
  const x = (i: number) => pad.l + (points.length === 1 ? 0.5 : i / n) * (W - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - (v - lo) / (hi - lo || 1)) * (H - pad.t - pad.b);
  const path = (key: "value" | "avg") =>
    points
      .map((p, i) => (p[key] === null ? null : `${x(i).toFixed(1)},${y(p[key] as number).toFixed(1)}`))
      .filter(Boolean)
      .map((s, i) => `${i ? "L" : "M"}${s}`)
      .join("");
  const [hover, setHover] = useState<number | null>(null);
  const ref = useRef<SVGSVGElement>(null);
  const onMove = (clientX: number) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const vx = ((clientX - r.left) / r.width) * W;
    setHover(Math.max(0, Math.min(points.length - 1, Math.round(((vx - pad.l) / (W - pad.l - pad.r)) * n))));
  };
  const hp = hover !== null ? points[hover] : null;
  return (
    <div className="relative">
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} className="block w-full rounded-md bg-panel" role="img" aria-label="Accuracy trend across analyzed games" onMouseMove={(e) => onMove(e.clientX)} onMouseLeave={() => setHover(null)}>
        {[lo, (lo + hi) / 2, hi].map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} stroke="#2a2e33" strokeWidth={1} />
            <text x={pad.l - 4} y={y(v) + 3} fontSize={8.5} textAnchor="end" fill="#6b7177">
              {Math.round(v)}
            </text>
          </g>
        ))}
        <path d={path("avg")} fill="none" stroke="#e76624" strokeWidth={2} strokeLinejoin="round" />
        <path d={path("value")} fill="none" stroke="#338ced" strokeWidth={2} strokeLinejoin="round" />
        {points.map((p, i) => p.value !== null && <circle key={i} cx={x(i)} cy={y(p.value)} r={4} fill="#338ced" stroke="#15171a" strokeWidth={2} />)}
        {hp && hover !== null && <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="#9aa0a6" strokeWidth={1} pointerEvents="none" />}
      </svg>
      {hp && (
        <div className="pointer-events-none absolute top-1 rounded-md border border-line-2 bg-panel-2/95 px-2 py-1 text-[11px] shadow-lg" style={{ left: `${Math.min(62, Math.max(2, (x(hover!) / W) * 100 - 12))}%` }}>
          <div className="font-medium text-ink">{hp.label}</div>
          {hp.date && <div className="text-ink-3">{hp.date}</div>}
          <div className="tabular text-ink-2">Accuracy {hp.value?.toFixed(1) ?? "-"}</div>
          <div className="tabular text-ink-2">Moving avg {hp.avg?.toFixed(1) ?? "-"}</div>
        </div>
      )}
      <div className="mt-1 flex gap-3 text-[10.5px] text-ink-2">
        <span className="flex items-center gap-1">
          <span className="h-0.5 w-3 rounded bg-series" aria-hidden /> Accuracy per game
        </span>
        <span className="flex items-center gap-1">
          <span className="h-0.5 w-3 rounded bg-series-2" aria-hidden /> Moving average
        </span>
      </div>
    </div>
  );
}

export function TableToggle({ table, onChange }: { table: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex rounded-md border border-line text-[10.5px]" role="group" aria-label="View">
      {(["Chart", "Table"] as const).map((v) => (
        <button
          key={v}
          type="button"
          aria-pressed={(v === "Table") === table}
          onClick={() => onChange(v === "Table")}
          className={cx("px-2 py-0.5", (v === "Table") === table ? "bg-white/10 text-ink" : "text-ink-3 hover:text-ink")}
        >
          {v}
        </button>
      ))}
    </div>
  );
}
