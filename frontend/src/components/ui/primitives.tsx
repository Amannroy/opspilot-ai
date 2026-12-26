import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/format";

export function Card({ className, ...rest }: ComponentProps<"div">) {
  return <div className={cn("rounded-xl border border-line bg-surface", className)} {...rest} />;
}

export function CardHeader({ title, description, icon, action, id }: {
  title: ReactNode;
  description?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
  id?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
      <div className="flex min-w-0 items-start gap-3">
        {icon && <span className="mt-0.5 text-fg-subtle" aria-hidden>{icon}</span>}
        <div className="min-w-0">
          <h2 id={id} className="text-sm font-semibold text-fg">{title}</h2>
          {description && <p className="mt-0.5 text-sm text-fg-muted">{description}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

type Tone = "neutral" | "accent" | "green" | "amber" | "red" | "sky" | "violet";

const tones: Record<Tone, string> = {
  neutral: "border-line-strong bg-surface-2 text-fg-muted",
  accent: "border-accent/30 bg-accent-soft text-indigo-200",
  green: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  amber: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  red: "border-red-500/30 bg-red-500/10 text-red-300",
  sky: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  violet: "border-violet-500/30 bg-violet-500/10 text-violet-300",
};

export function Badge({ tone = "neutral", className, children, ...rest }: ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap", tones[tone], className)}
      {...rest}
    >
      {children}
    </span>
  );
}

type CalloutTone = "info" | "warning" | "danger" | "success";

const calloutStyles: Record<CalloutTone, { box: string; icon: ReactNode }> = {
  info: { box: "border-sky-500/25 bg-sky-500/[0.07] text-sky-100", icon: <Info className="size-4 text-sky-300" /> },
  warning: { box: "border-amber-500/25 bg-amber-500/[0.07] text-amber-100", icon: <AlertTriangle className="size-4 text-amber-300" /> },
  danger: { box: "border-red-500/25 bg-red-500/[0.07] text-red-100", icon: <XCircle className="size-4 text-red-300" /> },
  success: { box: "border-emerald-500/25 bg-emerald-500/[0.07] text-emerald-100", icon: <CheckCircle2 className="size-4 text-emerald-300" /> },
};

export function Callout({ tone = "info", title, children, className, role }: {
  tone?: CalloutTone;
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  role?: "alert" | "status";
}) {
  const style = calloutStyles[tone];
  return (
    <div role={role} className={cn("flex gap-3 rounded-lg border px-4 py-3 text-sm", style.box, className)}>
      <span className="mt-0.5 shrink-0" aria-hidden>{style.icon}</span>
      <div className="min-w-0 space-y-1">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className="text-[0.8125rem] leading-relaxed opacity-90">{children}</div>}
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-surface-3", className)} aria-hidden />;
}

export function EmptyState({ icon, title, description, action }: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line-strong px-6 py-14 text-center">
      <div className="mb-4 flex size-11 items-center justify-center rounded-full border border-line bg-surface-2 text-fg-muted" aria-hidden>
        {icon}
      </div>
      <h2 className="text-sm font-semibold">{title}</h2>
      <p className="mt-1 max-w-sm text-sm text-fg-muted">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-fg-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export const inputClasses =
  "w-full rounded-lg border border-line-strong bg-surface-2 px-3 py-2 text-sm text-fg placeholder:text-fg-subtle " +
  "transition-colors hover:border-zinc-600 focus:border-accent focus:outline-none focus-visible:outline-none " +
  "focus:ring-2 focus:ring-accent/30 aria-[invalid=true]:border-red-500/60 disabled:opacity-60";

export function Field({ id, label, hint, error, children, trailing }: {
  id: string;
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-fg">{label}</label>
        {trailing}
      </div>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-xs text-red-300" role="alert">{error}</p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-xs text-fg-subtle">{hint}</p>
      ) : null}
    </div>
  );
}
