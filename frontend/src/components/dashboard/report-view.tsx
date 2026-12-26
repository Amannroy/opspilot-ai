import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  CircleHelp,
  FileSearch,
  GitCompareArrows,
  Lightbulb,
  ListChecks,
  ListTree,
  Quote,
  ShieldAlert,
  ShieldQuestion,
  TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";
import { ConfidenceBadge, DataSourceBadge, PriorityBadge } from "@/components/status-badges";
import { Badge, Callout, Card, CardHeader } from "@/components/ui/primitives";
import { AGENT_LABELS } from "@/lib/format";
import type { AgentRun, InvestigationReport } from "@/lib/types";

export function evidenceAnchor(id: string) {
  return `evidence-${id.replace(/[^A-Za-z0-9-]/g, "-")}`;
}

function Citations({ ids }: { ids: string[] }) {
  if (ids.length === 0) return null;
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-middle">
      {ids.map((id) => (
        <a
          key={id}
          href={`#${evidenceAnchor(id)}`}
          className="rounded border border-line-strong bg-surface-2 px-1 py-px font-mono text-[0.7rem] text-indigo-200 hover:border-accent/60"
          aria-label={`Evidence ${id}`}
        >
          {id}
        </a>
      ))}
    </span>
  );
}

function Section({ title, icon, description, children, count }: {
  title: string;
  icon: ReactNode;
  description?: string;
  children: ReactNode;
  count?: number;
}) {
  const id = `section-${title.toLowerCase().replace(/[^a-z]+/g, "-")}`;
  return (
    <Card aria-labelledby={id} role="region">
      <CardHeader
        id={id}
        icon={icon}
        title={<>{title}{count !== undefined && <span className="ml-2 font-normal text-fg-subtle"><span className="sr-only">(</span>{count}<span className="sr-only"> items)</span></span>}</>}
        description={description}
      />
      <div className="px-5 py-4">{children}</div>
    </Card>
  );
}

const agentTone = { completed: "green", insufficient: "amber", skipped: "neutral", failed: "red", fallback: "amber" } as const;

function AgentRow({ run }: { run: AgentRun }) {
  const toolCalls = (run.details.tool_calls as { tool: string; arguments?: Record<string, unknown>; ok?: boolean }[] | undefined) ?? [];
  const rejected = (run.details.rejected_calls as { tool: string; reason: string }[] | undefined) ?? [];
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-sm font-medium">
          <Bot className="size-4 text-fg-subtle" aria-hidden />
          {AGENT_LABELS[run.agent] ?? run.agent}
        </span>
        <span className="flex items-center gap-2">
          {run.total_tokens > 0 && (
            <span className="font-mono text-xs text-fg-subtle">
              {run.total_tokens.toLocaleString()} tokens · {run.latency_seconds.toFixed(1)}s
            </span>
          )}
          <Badge tone={agentTone[run.status]} className="capitalize">{run.status}</Badge>
        </span>
      </div>
      {run.reason && <p className="mt-1 text-sm text-fg-muted">{run.reason}</p>}
      {toolCalls.length > 0 && (
        <p className="mt-1.5 text-xs text-fg-muted">
          Tools chosen by the model:{" "}
          {toolCalls.map((c, i) => (
            <code key={i} className="mr-1.5 font-mono text-fg">
              {c.tool}({Object.values(c.arguments ?? {}).join(", ")})
            </code>
          ))}
        </p>
      )}
      {rejected.length > 0 && (
        <p className="mt-1 text-xs text-amber-300">
          Refused tool calls: {rejected.map((r) => `${r.tool} (${r.reason})`).join("; ")}
        </p>
      )}
    </li>
  );
}

/**
 * `isDemo` comes from the investigation itself (a ShopKart scenario), not from the evidence: a
 * user's own incident can cite fictional runbook excerpts, which must not make the whole report
 * look like simulated data. Each evidence item still shows its own data-source badge.
 */
export function ReportView({ report, isDemo }: { report: InvestigationReport; isDemo: boolean }) {
  const simulated = isDemo;
  const top = report.hypotheses[0];
  const topIsSupported = top && top.confidence !== "low";
  const others = report.hypotheses.slice(1);

  return (
    <div className="space-y-5">
      {/* Summary */}
      <Card>
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-2">
            {report.suggested_priority ? (
              <PriorityBadge priority={report.suggested_priority} label="Suggested priority" />
            ) : (
              <Badge tone="neutral">No suggested priority</Badge>
            )}
            {report.evidence_sufficient ? (
              <Badge tone="green"><CheckCircle2 className="size-3" aria-hidden /> Evidence sufficient</Badge>
            ) : (
              <Badge tone="amber"><CircleHelp className="size-3" aria-hidden /> Insufficient evidence</Badge>
            )}
            {simulated && <DataSourceBadge source="simulated" />}
            {report.generated_by === "fallback" && <Badge tone="amber">Fallback report</Badge>}
          </div>
          <div>
            <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Incident summary</h2>
            <p className="mt-1.5 text-[0.95rem] leading-relaxed">{report.summary}</p>
          </div>
          <Callout tone={simulated ? "info" : "warning"} title={simulated ? "Simulated demo data" : "Based on data you provided"}>
            {report.data_notice}
          </Callout>
          {report.generated_by === "fallback" && (
            <Callout tone="warning" title="The final AI step did not complete">
              This report lists the validated findings of the agents that did run, without an AI-written synthesis or a
              suggested priority. You can still review it and choose a priority yourself.
            </Callout>
          )}
        </div>
      </Card>

      {/* Likely root cause */}
      <Section title="Most likely cause" icon={<Lightbulb className="size-4" />} description="A hypothesis, not a confirmed fact. Confidence reflects the cited evidence.">
        {top ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <ConfidenceBadge confidence={top.confidence} />
              {!topIsSupported && <Badge tone="amber">Weakly supported</Badge>}
            </div>
            <p className="text-sm leading-relaxed">
              {top.statement}
              <Citations ids={top.evidence_ids} />
            </p>
            {!report.evidence_sufficient && (
              <p className="text-sm text-amber-200/90">
                The evidence was judged insufficient to confirm this. Treat it as a lead to verify.
              </p>
            )}
          </div>
        ) : (
          <p className="text-sm text-fg-muted">
            No cause could be identified from the available evidence. See the missing information below for what would
            help.
          </p>
        )}
      </Section>

      {report.conflicts.length > 0 && (
        <Section title="Conflicting findings" icon={<GitCompareArrows className="size-4 text-amber-300" />} count={report.conflicts.length} description="Where agents or evidence disagree. Review these before relying on the report.">
          <ul className="space-y-2">
            {report.conflicts.map((c, i) => (
              <li key={i} className="flex gap-2 text-sm leading-relaxed text-amber-100/90">
                <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-300" aria-hidden />
                <span>{c.description}<Citations ids={c.evidence_ids} /></span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title="Confirmed facts" icon={<CheckCircle2 className="size-4" />} count={report.confirmed_facts.length} description="Shown directly by cited log lines or tool results.">
          {report.confirmed_facts.length ? (
            <ul className="space-y-2.5">
              {report.confirmed_facts.map((f, i) => (
                <li key={i} className="text-sm leading-relaxed text-fg-muted">{f.statement}<Citations ids={f.evidence_ids} /></li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-fg-muted">No facts could be confirmed from the evidence.</p>
          )}
        </Section>

        <Section title="Missing information" icon={<ShieldQuestion className="size-4" />} count={report.missing_information.length} description="What would make the conclusion stronger.">
          {report.missing_information.length ? (
            <ul className="list-disc space-y-1.5 pl-5 text-sm text-fg-muted marker:text-fg-subtle">
              {report.missing_information.map((m, i) => <li key={i}>{m}</li>)}
            </ul>
          ) : (
            <p className="text-sm text-fg-muted">Nothing listed.</p>
          )}
        </Section>
      </div>

      {others.length > 0 && (
        <Section title="Other possible causes" icon={<ListTree className="size-4" />} count={others.length}>
          <ul className="space-y-3">
            {others.map((h, i) => (
              <li key={i} className="space-y-1">
                <ConfidenceBadge confidence={h.confidence} />
                <p className="text-sm leading-relaxed text-fg-muted">{h.statement}<Citations ids={h.evidence_ids} /></p>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Recommended next steps" icon={<ListChecks className="size-4" />} count={report.recommendations.length} description="Advice for an engineer. OpsPilot never executes these actions.">
        {report.recommendations.length ? (
          <ol className="space-y-3">
            {report.recommendations.map((r, i) => (
              <li key={i} className="flex gap-3">
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-surface-3 font-mono text-xs text-fg-muted">{i + 1}</span>
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium">{r.action}</p>
                    {r.requires_approval && (
                      <Badge tone="amber"><ShieldAlert className="size-3" aria-hidden /> Requires human approval</Badge>
                    )}
                  </div>
                  <p className="text-sm text-fg-muted">{r.rationale}<Citations ids={r.evidence_ids} /></p>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm text-fg-muted">No recommendations.</p>
        )}
      </Section>

      <Section title="Evidence" icon={<Quote className="size-4" />} count={report.evidence.length} description="Every item cited in this report, and only those. Each one shows where it came from.">
        {report.evidence.length ? (
          <ul className="divide-y divide-line">
            {report.evidence.map((e) => (
              <li key={e.id} id={evidenceAnchor(e.id)} className="scroll-mt-24 py-3 first:pt-0 last:pb-0 target:rounded-lg target:bg-accent-soft target:px-2">
                <div className="flex flex-wrap items-center gap-2">
                  <code className="font-mono text-xs font-medium text-indigo-200">{e.id}</code>
                  <span className="text-xs text-fg-subtle">{e.source}</span>
                  <DataSourceBadge source={e.data_source} />
                </div>
                <pre className="mt-1.5 overflow-x-auto rounded-md bg-surface-2 px-3 py-2 font-mono text-xs leading-relaxed whitespace-pre-wrap break-words text-fg-muted">
                  {e.excerpt}
                </pre>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">No evidence was cited.</p>
        )}
      </Section>

      {report.suspicious_inputs.length > 0 && (
        <Section title="Ignored instructions in the data" icon={<TriangleAlert className="size-4 text-amber-300" />} count={report.suspicious_inputs.length} description="Text that looked like instructions to the AI (possible prompt injection). It was treated as data and never used as evidence.">
          <ul className="space-y-1.5 text-sm text-fg-muted">
            {report.suspicious_inputs.map((s, i) => <li key={i}>{s}</li>)}
          </ul>
        </Section>
      )}

      <Section title="What each agent did" icon={<FileSearch className="size-4" />} description="The real audit trail of this run, including skipped agents and why.">
        <ul className="divide-y divide-line">
          {report.agents.map((run) => <AgentRow key={run.agent} run={run} />)}
        </ul>
        {report.route.length > 0 && (
          <details className="mt-4 rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm">
            <summary className="cursor-pointer text-fg-muted">Supervisor decisions ({report.route.length})</summary>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs text-fg-muted">
              {report.route.map((r, i) => <li key={i}>{r}</li>)}
            </ol>
          </details>
        )}
        <p className="mt-4 font-mono text-xs text-fg-subtle">
          {report.usage.llm_calls} LLM calls · {report.usage.total_tokens.toLocaleString()} tokens ({report.usage.input_tokens.toLocaleString()} in /{" "}
          {report.usage.output_tokens.toLocaleString()} out) · {report.usage.latency_seconds.toFixed(1)}s of model time
        </p>
      </Section>

      {report.warnings.length > 0 && (
        <details className="rounded-xl border border-line bg-surface px-5 py-4 text-sm">
          <summary className="cursor-pointer font-medium">Validation notes ({report.warnings.length})</summary>
          <p className="mt-1 text-xs text-fg-subtle">Corrections OpsPilot&apos;s own code applied to the AI output: removed citations, lowered confidence, flagged contradictions.</p>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-fg-muted marker:text-fg-subtle">
            {report.warnings.map((w, i) => <li key={i}>{w}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}
