"use client";

import { ChevronRight, FlaskConical, History, Plus, RefreshCw, Ticket as TicketIcon, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ApprovalBadge, PriorityBadge, StatusBadge } from "@/components/status-badges";
import { Button, LinkButton } from "@/components/ui/button";
import { Badge, Callout, Card, EmptyState, Skeleton } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import { formatRelative, investigationTitle } from "@/lib/format";
import type { Investigation } from "@/lib/types";

function useInvestigations() {
  const [items, setItems] = useState<Investigation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    api<Investigation[]>("/investigations", { signal: controller.signal })
      .then((list) => {
        setItems(list);
        setError(null);
      })
      .catch((e) => !controller.signal.aborted && setError(e instanceof ApiError ? e.message : "Could not load investigations."));
    return () => controller.abort();
  }, [generation]);

  const reload = useCallback(() => setGeneration((n) => n + 1), []);
  return { items, error, reload };
}

function ListSkeleton() {
  return (
    <Card className="divide-y divide-line" aria-busy="true" aria-label="Loading">
      {[0, 1, 2].map((i) => (
        <div key={i} className="space-y-2 p-4">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      ))}
    </Card>
  );
}

function LoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Callout tone="danger" role="alert" title="Could not load your data">
      {message}
      <div className="mt-2">
        <Button size="sm" variant="secondary" icon={<RefreshCw className="size-3.5" aria-hidden />} onClick={onRetry}>Retry</Button>
      </div>
    </Callout>
  );
}

export function InvestigationHistory() {
  const { items, error, reload } = useInvestigations();
  if (error) return <LoadError message={error} onRetry={reload} />;
  if (!items) return <ListSkeleton />;
  if (items.length === 0)
    return (
      <EmptyState
        icon={<History className="size-5" />}
        title="No investigations yet"
        description="Start one with a ShopKart demo scenario. It will appear here with its report and decision."
        action={<LinkButton href="/dashboard" icon={<Plus className="size-4" aria-hidden />}>New investigation</LinkButton>}
      />
    );

  return (
    <Card>
      <ul className="divide-y divide-line">
        {items.map((inv) => (
          <li key={inv.id}>
            <Link href={`/dashboard/investigations/${inv.id}`} className="group flex items-center gap-4 px-4 py-3.5 transition-colors hover:bg-surface-2 sm:px-5">
              <span className="hidden size-8 shrink-0 items-center justify-center rounded-lg border border-line bg-surface-2 text-fg-subtle sm:flex" aria-hidden>
                {inv.scenario_id ? <FlaskConical className="size-4" /> : <Upload className="size-4" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{investigationTitle(inv)}</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                  <StatusBadge status={inv.status} />
                  {inv.status !== "running" && <ApprovalBadge status={inv.approval_status} />}
                  {inv.report?.suggested_priority && <PriorityBadge priority={inv.report.suggested_priority} label="AI" />}
                  {inv.ticket && <Badge tone="green"><TicketIcon className="size-3" aria-hidden /> Ticket</Badge>}
                  <span className="text-xs text-fg-subtle">{inv.scenario_id ? "Demo scenario" : "Your incident"} · {formatRelative(inv.created_at)}</span>
                </div>
              </div>
              <ChevronRight className="size-4 shrink-0 text-fg-subtle transition-transform group-hover:translate-x-0.5" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function TicketList() {
  const { items, error, reload } = useInvestigations();
  if (error) return <LoadError message={error} onRetry={reload} />;
  if (!items) return <ListSkeleton />;
  const withTickets = items.filter((inv) => inv.ticket);
  if (withTickets.length === 0)
    return (
      <EmptyState
        icon={<TicketIcon className="size-5" />}
        title="No tickets yet"
        description="A ticket is created only when you approve a completed investigation report."
        action={<LinkButton href="/dashboard/investigations" variant="secondary">Review investigations</LinkButton>}
      />
    );

  return (
    <Card className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">
        <caption className="sr-only">Incident tickets</caption>
        <thead className="border-b border-line text-xs text-fg-subtle">
          <tr>
            <th scope="col" className="px-5 py-3 font-medium">Ticket</th>
            <th scope="col" className="px-3 py-3 font-medium">Priority</th>
            <th scope="col" className="px-3 py-3 font-medium">AI suggested</th>
            <th scope="col" className="px-3 py-3 font-medium">Status</th>
            <th scope="col" className="px-5 py-3 font-medium">Created</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {withTickets.map((inv) => {
            const t = inv.ticket!;
            return (
              <tr key={t.id} className="hover:bg-surface-2">
                <td className="max-w-md px-5 py-3">
                  <Link href={`/dashboard/investigations/${inv.id}`} className="line-clamp-2 hover:text-accent">{t.title}</Link>
                  {t.is_demo && <Badge tone="sky" className="mt-1">Demo</Badge>}
                </td>
                <td className="px-3 py-3"><PriorityBadge priority={t.priority} /></td>
                <td className="px-3 py-3 text-fg-muted capitalize">{t.ai_suggested_priority ?? "None"}</td>
                <td className="px-3 py-3"><Badge tone="green" className="capitalize">{t.status}</Badge></td>
                <td className="px-5 py-3 text-fg-muted">{formatRelative(t.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}
