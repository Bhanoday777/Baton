import type { ButtonHTMLAttributes, ReactNode } from "react";

export const label = "font-cond text-[11px] font-medium uppercase tracking-[0.14em] text-muted";
export const mono = "font-mono tabular-nums";
export const field = "h-8 w-full rounded-sm border border-hair bg-bg px-2 font-sans text-sm text-ink";

export function Button({ primary, className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { primary?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      className={`press h-8 rounded-sm border px-3 font-cond text-xs font-semibold uppercase tracking-[0.14em] disabled:cursor-not-allowed disabled:opacity-40 ${
        primary ? "border-signal bg-signal text-bg" : "border-hair bg-panel text-ink hover:border-muted"
      } ${className}`}
    />
  );
}

/** A row of mutually exclusive buttons. */
export function Segmented<T extends string | number>(props: {
  value: T;
  options: { value: T; text: string }[];
  onChange: (v: T) => void;
  name: string;
}) {
  return (
    <div role="group" aria-label={props.name} className="flex h-8 overflow-hidden rounded-sm border border-hair">
      {props.options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === props.value}
          onClick={() => props.onChange(o.value)}
          className={`border-r border-hair px-2.5 font-cond text-xs font-semibold uppercase tracking-[0.12em] last:border-r-0 ${
            o.value === props.value ? "bg-ink text-bg" : "bg-panel text-muted hover:text-ink"
          }`}
        >
          {o.text}
        </button>
      ))}
    </div>
  );
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="border-b border-hair px-3 py-3 last:border-b-0">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h2 className={label}>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Square({ color, size = 8 }: { color: string; size?: number }) {
  return <span aria-hidden className="inline-block shrink-0 rounded-[1px]" style={{ background: color, width: size, height: size }} />;
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error"; children: ReactNode }) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-sm border bg-panel px-4 py-3 text-sm ${tone === "error" ? "border-late text-ink" : "border-hair text-muted"}`}
    >
      {children}
    </div>
  );
}
