/** Full-screen, transparent window: drag a rectangle around the chessboard. Esc cancels. */
import { useEffect, useRef, useState } from "react";

import { bridge } from "../services/bridge";

interface Rect { x: number; y: number; width: number; height: number }

export function RegionSelector() {
  const [start, setStart] = useState<{ x: number; y: number } | null>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const [done, setDone] = useState(false);
  const submitted = useRef(false);

  const submit = (r: Rect | null) => {
    if (submitted.current) return;
    submitted.current = true;
    void bridge.submitRegion(r);
  };

  useEffect(() => {
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") submit(null);
      if (e.key === "Enter" && rect && done) submit(rect);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rect, done]);

  const norm = (a: { x: number; y: number }, b: { x: number; y: number }): Rect => ({
    x: Math.round(Math.min(a.x, b.x)),
    y: Math.round(Math.min(a.y, b.y)),
    width: Math.round(Math.abs(a.x - b.x)),
    height: Math.round(Math.abs(a.y - b.y)),
  });

  const valid = rect && rect.width >= 64 && rect.height >= 64;

  return (
    <div
      className="fixed inset-0 cursor-crosshair select-none"
      style={{ background: rect ? "transparent" : "rgba(8,9,11,0.35)" }}
      data-testid="region-selector"
      onMouseDown={(e) => {
        if (e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
        setDone(false);
        setStart({ x: e.clientX, y: e.clientY });
        setRect({ x: e.clientX, y: e.clientY, width: 0, height: 0 });
      }}
      onMouseMove={(e) => start && setRect(norm(start, { x: e.clientX, y: e.clientY }))}
      onMouseUp={() => {
        if (!start) return;
        setStart(null);
        setDone(true);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        submit(null);
      }}
    >
      {rect && (
        <div
          className="absolute border-2 border-series"
          style={{ left: rect.x, top: rect.y, width: rect.width, height: rect.height, boxShadow: "0 0 0 9999px rgba(8,9,11,0.45)" }}
        >
          <span className="tabular absolute -top-6 left-0 rounded bg-panel-2 px-1.5 py-0.5 text-[11px] text-ink">
            {rect.width} × {rect.height}
          </span>
          {done && (
            <div className="absolute -bottom-10 right-0 flex gap-1.5">
              <button type="button" className="rounded-md border border-line-2 bg-panel-2 px-2.5 py-1 text-[12px] text-ink hover:bg-panel-3" onClick={() => submit(null)}>
                Cancel
              </button>
              <button
                type="button"
                disabled={!valid}
                className="rounded-md bg-series px-2.5 py-1 text-[12px] font-medium text-white disabled:opacity-40"
                onClick={() => rect && submit(rect)}
              >
                Use this area
              </button>
            </div>
          )}
        </div>
      )}
      {!rect && (
        <div className="pointer-events-none absolute left-1/2 top-10 -translate-x-1/2 rounded-lg border border-line-2 bg-panel-2/95 px-4 py-2 text-[13px] text-ink shadow-xl">
          Drag a box around the whole chessboard. Press Esc to cancel.
        </div>
      )}
      {done && rect && !valid && (
        <div className="pointer-events-none absolute left-1/2 top-10 -translate-x-1/2 rounded-lg bg-panel-2/95 px-4 py-2 text-[13px] text-warn">That area is too small. Drag again.</div>
      )}
    </div>
  );
}
