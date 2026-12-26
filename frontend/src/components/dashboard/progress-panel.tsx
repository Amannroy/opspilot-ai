"use client";

import { Activity, Clock, Gauge, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Callout, Card } from "@/components/ui/primitives";
import { formatDuration } from "@/lib/format";
import type { ApiError } from "@/lib/api";

const steps = ["Log Analysis", "Knowledge (RAG)", "Diagnostics (MCP)", "Resolution"];

/**
 * Honest progress: the backend only reports "running" until the report is saved, so we show
 * that real status and the elapsed time. We never animate fake per-agent progress; the real
 * agent-by-agent audit trail appears in the report once the run finishes.
 */
export function ProgressPanel({ createdAt, pollError, retryAt, gaveUp, onRetry }: {
  createdAt: string;
  pollError: ApiError | null;
  retryAt: number | null;
  gaveUp: boolean;
  onRetry: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const elapsed = (now - new Date(createdAt).getTime()) / 1000;
  const retryIn = retryAt ? Math.max(0, Math.ceil((retryAt - now) / 1000)) : null;

  return (
    <Card className="overflow-hidden">
      <div className="relative h-0.5 overflow-hidden bg-surface-3" aria-hidden>
        <div className="absolute inset-y-0 w-1/3 animate-indeterminate bg-accent" />
      </div>
      <div className="space-y-5 p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div role="status" aria-live="polite">
            <p className="flex items-center gap-2 text-sm font-medium">
              <Activity className="size-4 text-accent" aria-hidden />
              Investigation running on the server
            </p>
            <p className="mt-1 text-sm text-fg-muted">
              Backend status: <code className="rounded bg-surface-3 px-1 py-px font-mono text-xs text-fg">running</code>.
              This page checks again every 3 seconds and updates when the report is ready.
            </p>
          </div>
          <p className="flex items-center gap-1.5 font-mono text-sm text-fg-muted" aria-label={`Elapsed time ${formatDuration(elapsed)}`}>
            <Clock className="size-4" aria-hidden />
            {formatDuration(elapsed)}
          </p>
        </div>

        <div>
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">What runs, in this order</p>
          <ol className="mt-2 flex flex-wrap items-center gap-2 text-sm text-fg-muted">
            {steps.map((step, i) => (
              <li key={step} className="flex items-center gap-2">
                <span className="rounded-md border border-line bg-surface-2 px-2 py-1">{step}</span>
                {i < steps.length - 1 && <span className="text-fg-subtle" aria-hidden>→</span>}
              </li>
            ))}
          </ol>
          <p className="mt-2 text-xs text-fg-subtle">
            Live per-agent progress is not reported by the backend yet. Agents may be skipped when their inputs are
            unavailable; the report shows exactly what ran.
          </p>
        </div>

        <Callout tone="info" title="Why it can take a few minutes">
          <span className="inline-flex items-start gap-1.5">
            <Gauge className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            OpsPilot uses a free AI plan limited to roughly 8,000 tokens per minute. A full investigation needs about
            14,000, so the server waits for the quota between agents. Usually 1–3 minutes.
          </span>
        </Callout>

        {pollError && (
          <Callout tone="warning" role="alert" title="Having trouble checking the status">
            {pollError.message}{" "}
            {gaveUp ? "Automatic checking has stopped." : retryIn !== null ? `Retrying in ${retryIn}s.` : null}
            {gaveUp && (
              <div className="mt-2">
                <Button size="sm" variant="secondary" icon={<RefreshCw className="size-3.5" aria-hidden />} onClick={onRetry}>
                  Check again
                </Button>
              </div>
            )}
          </Callout>
        )}
      </div>
    </Card>
  );
}
