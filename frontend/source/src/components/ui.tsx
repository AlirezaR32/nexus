import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import Icon from "./Icon";

export function cn(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

/* ------------------------------------------------------------------ card -- */
export function Card({
  title,
  subtitle,
  right,
  children,
  className,
  bodyClass,
  icon,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  right?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  bodyClass?: string;
  icon?: string;
}) {
  return (
    <section className={cn("panel flex flex-col overflow-hidden", className)}>
      {(title || right) && (
        <header className="flex items-start justify-between gap-3 border-b border-white/[0.05] px-4 py-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-[13px] font-medium text-slate-200">
              {icon && <Icon name={icon} size={14} className="text-accent/70" />}
              {title}
            </h2>
            {subtitle && <p className="mt-0.5 truncate text-2xs text-slate-500">{subtitle}</p>}
          </div>
          {right && <div className="flex shrink-0 items-center gap-1.5">{right}</div>}
        </header>
      )}
      <div className={cn("flex-1", bodyClass ?? "p-4")}>{children}</div>
    </section>
  );
}

/* ----------------------------------------------------------------- badge -- */
const TONES: Record<string, string> = {
  neutral: "border-white/10 bg-white/[0.04] text-slate-400",
  ok: "border-good/25 bg-good/10 text-good",
  warn: "border-warn/25 bg-warn/10 text-warn",
  danger: "border-danger/25 bg-danger/10 text-danger",
  info: "border-accent/25 bg-accent/10 text-accent",
  muted: "border-white/[0.06] bg-white/[0.02] text-slate-500",
};

export function Badge({
  tone = "neutral",
  children,
  className,
  dot,
  title,
}: {
  tone?: keyof typeof TONES | string;
  children: React.ReactNode;
  className?: string;
  dot?: boolean;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-1.5 py-0.5 text-2xs font-medium",
        TONES[tone] || TONES.neutral,
        className
      )}
    >
      {dot && <i className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

const STATE_TONE: Record<string, string> = {
  running: "ok",
  active: "ok",
  ok: "ok",
  healthy: "ok",
  executed: "ok",
  idle: "info",
  starting: "warn",
  stopping: "warn",
  waiting_approval: "warn",
  pending: "warn",
  unknown: "muted",
  registered: "muted",
  stopped: "muted",
  inactive: "muted",
  ended: "muted",
  rejected: "muted",
  failed: "danger",
  error: "danger",
  critical: "danger",
  authenticated: "ok",
};

export function StateBadge({ state, label }: { state?: string; label?: string }) {
  const s = (state || "unknown").toLowerCase();
  const tone = STATE_TONE[s] || "neutral";
  return (
    <Badge tone={tone} dot>
      {label || s.replace(/_/g, " ")}
    </Badge>
  );
}

export function Dot({ tone = "ok", pulse }: { tone?: string; pulse?: boolean }) {
  const color =
    tone === "danger" ? "bg-danger" : tone === "warn" ? "bg-warn" : tone === "muted" ? "bg-slate-600" : "bg-good";
  return <i className={cn("inline-block h-1.5 w-1.5 rounded-full", color, pulse && "animate-pulseDot")} />;
}

/* ------------------------------------------------------------------ stat -- */
export function Stat({
  label,
  value,
  hint,
  tone,
  children,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: "default" | "danger" | "warn" | "ok";
  children?: React.ReactNode;
}) {
  const color =
    tone === "danger" ? "text-danger" : tone === "warn" ? "text-warn" : tone === "ok" ? "text-good" : "text-slate-100";
  return (
    <div className="min-w-0">
      <div className="label">{label}</div>
      <div className={cn("mt-1 truncate text-[22px] font-semibold leading-none tracking-tight", color)}>
        {value}
      </div>
      {hint && <div className="mt-1 truncate text-2xs text-slate-500">{hint}</div>}
      {children}
    </div>
  );
}

/* ----------------------------------------------------------------- meter -- */
export function Meter({
  value,
  tone,
  height = 5,
}: {
  value: number;
  tone?: "auto" | "accent" | "danger" | "warn";
  height?: number;
}) {
  const v = Math.max(0, Math.min(100, value || 0));
  const color =
    tone === "danger" || (tone !== "accent" && v >= 90)
      ? "bg-danger"
      : tone === "warn" || (tone !== "accent" && v >= 75)
      ? "bg-warn"
      : "bg-accent";
  return (
    <div className="w-full overflow-hidden rounded-full bg-white/[0.06]" style={{ height }}>
      <div
        className={cn("h-full rounded-full transition-[width] duration-500", color)}
        style={{ width: `${v}%` }}
      />
    </div>
  );
}

/* ---------------------------------------------------------------- button -- */
export function Button({
  children,
  onClick,
  variant = "default",
  disabled,
  size = "md",
  title,
  type = "button",
  className,
}: {
  children: React.ReactNode;
  onClick?: (e: React.MouseEvent) => void;
  variant?: "default" | "primary" | "danger" | "ghost";
  disabled?: boolean;
  size?: "sm" | "md";
  title?: string;
  type?: "button" | "submit";
  className?: string;
}) {
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "btn",
        variant === "primary" && "btn-primary",
        variant === "danger" && "btn-danger",
        variant === "ghost" && "btn-ghost",
        size === "sm" && "px-2 py-1 text-[11.5px]",
        className
      )}
    >
      {children}
    </button>
  );
}

/* ----------------------------------------------------------------- modal -- */
export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-4 pt-[8vh] backdrop-blur-[2px] animate-fadeIn">
      <div
        className={cn("panel w-full animate-slideUp", wide ? "max-w-3xl" : "max-w-lg")}
        role="dialog"
        aria-modal="true"
      >
        <header className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
          <h3 className="text-[13px] font-medium">{title}</h3>
          <button className="btn btn-ghost px-1.5 py-1" onClick={onClose} aria-label="Close">
            <Icon name="close" size={14} />
          </button>
        </header>
        <div className="max-h-[65vh] overflow-y-auto p-4">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-white/[0.06] px-4 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ tabs -- */
export function Tabs({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1 rounded-lg border border-white/[0.06] bg-ink-900/60 p-1">
      {tabs.map((t) => (
        <button
          key={t.id}
          onClick={() => onChange(t.id)}
          className={cn(
            "rounded-md px-2.5 py-1 text-[12px] transition-colors",
            value === t.id
              ? "bg-white/[0.07] text-slate-100"
              : "text-slate-500 hover:text-slate-300"
          )}
        >
          {t.label}
          {t.count !== undefined && (
            <span className="ml-1.5 text-2xs text-slate-500">{t.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

/* --------------------------------------------------------------- toasts --- */
type Toast = { id: number; msg: string; tone: "ok" | "danger" | "info" };
const ToastCtx = createContext<{ push: (msg: string, tone?: Toast["tone"]) => void }>({
  push: () => {},
});
export const useToast = () => useContext(ToastCtx);

export function ToastHost({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((msg: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, msg, tone }]);
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 5200);
  }, []);
  const value = useMemo(() => ({ push }), [push]);
  return (
    <ToastCtx.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[340px] flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            className={cn(
              "pointer-events-auto flex items-start gap-2 rounded-lg border px-3 py-2 text-[12.5px] shadow-panel animate-slideUp",
              t.tone === "ok"
                ? "border-good/30 bg-[#0d1a13] text-good"
                : t.tone === "danger"
                ? "border-danger/30 bg-[#1a0f11] text-danger"
                : "border-white/10 bg-ink-800 text-slate-300"
            )}
          >
            <Icon
              name={t.tone === "ok" ? "check" : t.tone === "danger" ? "x" : "bolt"}
              size={14}
              className="mt-0.5 shrink-0"
            />
            <span className="min-w-0 break-words">{t.msg}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/* ---------------------------------------------------------------- misc ---- */
export function Empty({ children, icon = "search" }: { children: React.ReactNode; icon?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-10 text-center text-slate-500">
      <Icon name={icon} size={20} className="opacity-50" />
      <p className="max-w-md text-[12.5px] leading-relaxed">{children}</p>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/15 border-t-accent",
        className
      )}
    />
  );
}

export function ErrorNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-danger/25 bg-danger/[0.06] px-3 py-2 text-[12px] text-danger/90">
      {children}
    </div>
  );
}

export function KeyValue({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1.5 text-[12.5px]">
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt className="text-slate-500">{k}</dt>
          <dd className="min-w-0 truncate text-slate-300">{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
