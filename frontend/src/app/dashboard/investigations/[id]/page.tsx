"use client";

import { ArrowLeft, FileX2, Plus, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DecisionPanel } from "@/components/dashboard/decision-panel";
import { ProgressPanel } from "@/components/dashboard/progress-panel";
import { ReportView } from "@/components/dashboard/report-view";
import { ApprovalBadge, StatusBadge } from "@/components/status-badges";
import { LinkButton } from "@/components/ui/button";
import { Callout, Card, EmptyState, Skeleton } from "@/components/ui/primitives";
import { formatDateTime } from "@/lib/format";
import { useInvestigation } from "@/lib/use-investigation";

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const { investigation, error, notFound, retryAt, gaveUp, update, retry } = useInvestigation(id);

  if (notFound) {
    return (
      <EmptyState
        icon={<FileX2 className="size-5" />}
        title="Investigation not found"
        description="It does not exist, or it belongs to another account or session."
        action={<LinkButton href="/dashboard/investigations" variant="secondary">Back to history</LinkButton>}
      />
    );
  }

  if (!investigation) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading investigation">
        <Skeleton className="h-5 w-40" />
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-48 w-full" />
        {error && <Callout tone="warning" role="alert" title="Could not load the investigation">{error.message}</Callout>}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <Link href="/dashboard/investigations" className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg">
          <ArrowLeft className="size-4" aria-hidden /> History
        </Link>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <StatusBadge status={investigation.status} />
          {investigation.status !== "running" && <ApprovalBadge status={investigation.approval_status} />}
          <span className="text-xs text-fg-subtle">Started {formatDateTime(investigation.created_at)}</span>
        </div>
        <h1 className="mt-2 text-xl font-semibold tracking-tight">Investigation</h1>
        <p className="mt-1 line-clamp-3 text-sm text-fg-muted">{investigation.description}</p>
      </div>

      {investigation.status === "running" && (
        <ProgressPanel createdAt={investigation.created_at} pollError={error} retryAt={retryAt} gaveUp={gaveUp} onRetry={retry} />
      )}

      {investigation.status === "failed" && (
        <Card className="p-5">
          <div className="flex items-start gap-3">
            <XCircle className="mt-0.5 size-5 shrink-0 text-red-300" aria-hidden />
            <div>
              <h2 className="text-sm font-semibold">The investigation could not be completed</h2>
              <p className="mt-1 text-sm text-fg-muted">{investigation.error_message ?? "An unknown error occurred."}</p>
              <LinkButton href="/dashboard" variant="secondary" size="sm" className="mt-3" icon={<Plus className="size-4" aria-hidden />}>
                Start a new investigation
              </LinkButton>
            </div>
          </div>
        </Card>
      )}

      {investigation.report && (
        <div className="grid items-start gap-6 xl:grid-cols-[1fr_340px]">
          <ReportView report={investigation.report} isDemo={investigation.scenario_id !== null} />
          <div className="xl:sticky xl:top-6">
            <DecisionPanel investigation={investigation} onUpdated={update} />
          </div>
        </div>
      )}

      {investigation.status === "failed" && !investigation.report && <DecisionPanel investigation={investigation} onUpdated={update} />}
    </div>
  );
}
