"use client";

import { Check, CircleSlash, Info, ShieldCheck, Ticket as TicketIcon, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { PriorityBadge } from "@/components/status-badges";
import { Button } from "@/components/ui/button";
import { Badge, Callout, Card, CardHeader, Field, inputClasses } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api";
import { capitalise, cn, formatDateTime } from "@/lib/format";
import { PRIORITIES, type Investigation, type Priority, type Ticket } from "@/lib/types";

const NO_EXECUTION =
  "Approving creates an incident ticket record in OpsPilot. It does not run, schedule or automate any of the recommended actions.";

export function TicketCard({ ticket }: { ticket: Ticket }) {
  const overridden = ticket.ai_suggested_priority && ticket.ai_suggested_priority !== ticket.priority;
  return (
    <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/[0.06] p-4">
      <div className="flex flex-wrap items-center gap-2">
        <TicketIcon className="size-4 text-emerald-300" aria-hidden />
        <span className="text-sm font-medium">Incident ticket created</span>
        {ticket.is_demo && <Badge tone="sky">Demo ticket</Badge>}
        <Badge tone="green" className="capitalize">{ticket.status}</Badge>
      </div>
      <p className="mt-2 text-sm">{ticket.title}</p>
      <dl className="mt-3 space-y-1.5 text-xs">
        <div className="flex items-center justify-between gap-3">
          <dt className="text-fg-subtle">Priority (your choice)</dt>
          <dd><PriorityBadge priority={ticket.priority} /></dd>
        </div>
        <div className="flex items-center justify-between gap-3">
          <dt className="text-fg-subtle">AI suggestion</dt>
          <dd className="text-right text-fg-muted">{ticket.ai_suggested_priority ? capitalise(ticket.ai_suggested_priority) : "None (fallback report)"}{overridden && " · overridden"}</dd>
        </div>
        <div className="flex items-center justify-between gap-3">
          <dt className="text-fg-subtle">Created</dt>
          <dd className="text-right text-fg-muted">{formatDateTime(ticket.created_at)}</dd>
        </div>
      </dl>
      <p className="mt-3 font-mono text-[0.7rem] text-fg-subtle">ID {ticket.id}</p>
    </div>
  );
}

export function DecisionPanel({ investigation, onUpdated }: { investigation: Investigation; onUpdated: (inv: Investigation) => void }) {
  const toast = useToast();
  const suggested = investigation.report?.suggested_priority ?? null;
  const [priority, setPriority] = useState<Priority | "">(suggested ?? "");
  const [confirming, setConfirming] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canApprove = investigation.status === "completed";

  async function decide(kind: "approve" | "reject") {
    if (busy) return;
    setBusy(kind);
    setError(null);
    try {
      const updated =
        kind === "approve"
          ? await api<Investigation>(`/investigations/${investigation.id}/approve`, { json: { priority: priority || null } })
          : await api<Investigation>(`/investigations/${investigation.id}/reject`, { json: { reason: reason.trim() } });
      onUpdated(updated);
      toast(
        kind === "approve"
          ? { tone: "success", title: "Ticket created", description: "The report was approved. No action was executed." }
          : { tone: "info", title: "Report rejected", description: "Your reason was saved and the report kept." },
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(null);
      setConfirming(false);
    }
  }

  // Final states: show the outcome, no more controls.
  if (investigation.approval_status === "approved") {
    return (
      <Card>
        <CardHeader icon={<ShieldCheck className="size-4 text-emerald-300" />} title="Approved" description={investigation.decided_at ? `Decided ${formatDateTime(investigation.decided_at)}. This decision is final.` : undefined} />
        <div className="space-y-3 p-5">
          {investigation.ticket && <TicketCard ticket={investigation.ticket} />}
          <p className="flex items-start gap-2 text-xs text-fg-subtle"><Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />{NO_EXECUTION}</p>
        </div>
      </Card>
    );
  }
  if (investigation.approval_status === "rejected") {
    return (
      <Card>
        <CardHeader icon={<CircleSlash className="size-4" />} title="Rejected" description={investigation.decided_at ? `Decided ${formatDateTime(investigation.decided_at)}. This decision is final; the report is kept for reference.` : undefined} />
        <div className="p-5">
          <p className="text-xs text-fg-subtle">Reason</p>
          <p className="mt-1 text-sm">{investigation.rejection_reason}</p>
        </div>
      </Card>
    );
  }

  const reasonLength = reason.trim().length;
  const reasonValid = reasonLength >= 5 && reasonLength <= 500;

  return (
    <Card>
      <CardHeader
        icon={<ShieldCheck className="size-4" />}
        title="Your decision"
        description={canApprove ? "Review the evidence, then approve to create a ticket or reject with a reason." : "This investigation failed, so it cannot be approved. You can close it with a reason."}
      />
      <div className="space-y-5 p-5">
        {error && <Callout tone="danger" role="alert" title={error} />}

        {canApprove && (
          <div className="space-y-4">
            <fieldset>
              <legend className="text-sm font-medium">Ticket priority</legend>
              <p className="mt-0.5 text-xs text-fg-subtle">
                {suggested ? <>The AI suggested <span className="text-fg-muted">{suggested}</span>. You decide.</> : "This report has no AI suggestion. Choose a priority."}
              </p>
              <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {PRIORITIES.map((p) => (
                  <label
                    key={p}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm capitalize transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                      priority === p ? "border-accent/60 bg-accent-soft text-fg" : "border-line bg-surface-2 text-fg-muted hover:border-line-strong",
                    )}
                  >
                    <input type="radio" name="priority" value={p} checked={priority === p} onChange={() => { setPriority(p); setConfirming(false); }} className="sr-only" />
                    {p}
                    {suggested === p && <span className="text-[0.65rem] font-medium text-fg-subtle">AI</span>}
                  </label>
                ))}
              </div>
            </fieldset>

            <Callout tone="info">{NO_EXECUTION}</Callout>

            {confirming ? (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line-strong bg-surface-2 p-3" role="group" aria-label="Confirm approval">
                <p className="mr-auto text-sm">
                  Create a <span className="font-medium capitalize">{priority}</span> priority ticket?
                </p>
                <Button variant="ghost" size="sm" onClick={() => setConfirming(false)} disabled={busy !== null}>Cancel</Button>
                <Button variant="success" size="sm" loading={busy === "approve"} onClick={() => decide("approve")} icon={<Check className="size-4" aria-hidden />} autoFocus>
                  Confirm approval
                </Button>
              </div>
            ) : (
              <Button variant="success" disabled={!priority || busy !== null} onClick={() => setConfirming(true)} icon={<Check className="size-4" aria-hidden />}>
                Approve and create ticket
              </Button>
            )}
          </div>
        )}

        <div className={cn(canApprove && "border-t border-line pt-5")}>
          {rejecting || !canApprove ? (
            <form
              className="space-y-3"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                if (reasonValid) decide("reject");
              }}
            >
              <Field id="reject-reason" label="Reason for rejecting" hint="5–500 characters. Saved with the investigation (secrets are redacted)." trailing={<span className="text-xs text-fg-subtle">{reasonLength}/500</span>}>
                <textarea
                  id="reject-reason"
                  rows={3}
                  maxLength={500}
                  className={cn(inputClasses, "resize-y")}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  aria-describedby="reject-reason-hint"
                  placeholder="e.g. Known issue already tracked in INC-42"
                />
              </Field>
              <div className="flex gap-2">
                <Button type="submit" variant="danger" disabled={!reasonValid || busy !== null} loading={busy === "reject"} icon={<X className="size-4" aria-hidden />}>
                  Reject report
                </Button>
                {canApprove && <Button variant="ghost" onClick={() => setRejecting(false)} disabled={busy !== null}>Cancel</Button>}
              </div>
            </form>
          ) : (
            <Button variant="ghost" onClick={() => setRejecting(true)} icon={<X className="size-4" aria-hidden />}>
              Reject instead
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}
