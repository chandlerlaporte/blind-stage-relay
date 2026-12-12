/** Small shared UI primitives in the graphite "terminal" style. */
import { ButtonHTMLAttributes, ReactNode } from "react";

export function cx(...c: (string | false | null | undefined)[]): string {
  return c.filter(Boolean).join(" ");
}

type Variant = "primary" | "ghost" | "subtle" | "danger";

export function Button({ variant = "subtle", size = "md", className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  const v: Record<Variant, string> = {
    primary: "bg-series/90 hover:bg-series text-white border-transparent",
    subtle: "bg-panel-3 hover:bg-[#2b3036] text-ink border-line",
    ghost: "bg-transparent hover:bg-white/5 text-ink-2 hover:text-ink border-transparent",
    danger: "bg-bad-fill/15 hover:bg-bad-fill/25 text-bad border-bad-fill/30",
  };
  return (
    <button
      type="button"
      className={cx(
        "no-drag inline-flex items-center justify-center gap-1.5 rounded-md border transition-colors duration-150 disabled:opacity-40 disabled:pointer-events-none",
        size === "sm" ? "h-7 px-2 text-xs" : "h-8 px-3 text-[13px]",
        v[variant],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function IconButton({ label, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx("no-drag inline-flex h-7 w-7 items-center justify-center rounded-md text-ink-2 transition-colors hover:bg-white/8 hover:text-ink disabled:opacity-40", className)}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Panel({ title, right, children, className }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-lg border border-line bg-panel-2/80", className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-3 py-1.5">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-ink-2">{title}</h3>
          {right}
        </header>
      )}
      <div className="p-3">{children}</div>
    </section>
  );
}

export function Badge({ tone = "neutral", children, className }: { tone?: "good" | "bad" | "gold" | "neutral" | "info" | "warn"; children: ReactNode; className?: string }) {
  const t = {
    good: "bg-good-fill/15 text-good border-good-fill/30",
    bad: "bg-bad-fill/15 text-bad border-bad-fill/30",
    gold: "bg-gold/12 text-gold border-gold/30",
    warn: "bg-warn/12 text-warn border-warn/30",
    info: "bg-series/15 text-[#8cc0f7] border-series/30",
    neutral: "bg-white/5 text-ink-2 border-line",
  }[tone];
  return <span className={cx("inline-flex items-center gap-1 rounded border px-1.5 py-px text-[11px] font-medium", t, className)}>{children}</span>;
}

export function Spinner({ className }: { className?: string }) {
  return <span role="status" aria-label="Loading" className={cx("inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/20 border-t-white/70", className)} />;
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-8 text-center text-ink-2">
      {icon && <div className="text-ink-3">{icon}</div>}
      <div className="text-[13px] font-medium text-ink">{title}</div>
      {children && <div className="max-w-[300px] text-xs leading-relaxed">{children}</div>}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-ink">{label}</span>
      {children}
      {hint && <span className="text-[11px] leading-snug text-ink-3">{hint}</span>}
    </label>
  );
}

export const inputCls =
  "no-drag h-8 rounded-md border border-line bg-panel px-2 text-[13px] text-ink placeholder:text-ink-3 focus:border-series/60 outline-none";

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx("no-drag relative h-5 w-9 shrink-0 rounded-full border transition-colors disabled:opacity-40", checked ? "border-series/60 bg-series/70" : "border-line-2 bg-panel-3")}
    >
      <span className={cx("absolute left-0 top-0.5 h-3.5 w-3.5 rounded-full bg-white transition-transform", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}
