import { ClipboardCheck, FileSearch, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/primitives";

/*
 * A static excerpt of a REAL report that OpsPilot produced during the Phase 7 end-to-end
 * evaluation (docs/evaluation/phase7-e2e-run1-reports.json, payment scenario), on the fictional
 * ShopKart demo data. It is shown on the landing page as an example only; the dashboard always
 * displays live results from the API.
 */
const facts = [
  { text: "payment-service v2.14.0 was rolled out at 13:40:02 to all instances.", ids: ["L1"] },
  { text: "RefundReconciliationJob held a DB connection for 412 s and 380 s (threshold 60 s).", ids: ["L4", "L6"] },
  { text: "DB pool usage reached 20/20 with waiting requests by 14:03:41, later 47 waiting.", ids: ["L8", "L13", "L20"] },
];

const recommendations = [
  { text: "Verify current DB pool metrics (in_use, waiting, size).", approval: false },
  { text: "Pause or disable the RefundReconciliationJob.", approval: true },
  { text: "Roll back payment-service to the previous version.", approval: true },
];

export function SampleReport() {
  return (
    <figure className="overflow-hidden rounded-xl border border-line bg-surface shadow-2xl shadow-black/50" aria-labelledby="sample-report-caption">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 px-4 py-3">
        <div className="flex items-center gap-2 text-sm font-medium">
          <FileSearch className="size-4 text-fg-subtle" aria-hidden />
          Investigation report
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge tone="sky">Sample · simulated ShopKart data</Badge>
          <Badge tone="red">Critical</Badge>
        </div>
      </div>

      <div className="space-y-5 p-5 text-sm">
        <div>
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Summary</p>
          <p className="mt-1.5 leading-relaxed text-fg">
            Checkout failures are caused by database connection pool exhaustion in the payment-service after the
            v2.14.0 release introduced long-running RefundReconciliationJob connections.
          </p>
        </div>

        <div>
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Confirmed facts</p>
          <ul className="mt-2 space-y-2">
            {facts.map((fact) => (
              <li key={fact.text} className="flex gap-2 leading-relaxed text-fg-muted">
                <span className="mt-2 size-1 shrink-0 rounded-full bg-fg-subtle" aria-hidden />
                <span>
                  {fact.text}{" "}
                  {fact.ids.map((id) => (
                    <code key={id} className="mr-1 rounded border border-line-strong bg-surface-2 px-1 py-px font-mono text-[0.7rem] text-indigo-200">
                      {id}
                    </code>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-lg border border-line bg-surface-2 p-3">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Most likely cause</p>
            <Badge tone="accent">high confidence</Badge>
          </div>
          <p className="mt-1.5 leading-relaxed text-fg-muted">
            The v2.14.0 release changed RefundReconciliationJob to hold DB connections for minutes, exhausting the
            pool and causing payment timeouts. <span className="text-fg-subtle">Cites 11 log lines.</span>
          </p>
        </div>

        <div>
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Recommended next steps</p>
          <ul className="mt-2 space-y-1.5">
            {recommendations.map((rec) => (
              <li key={rec.text} className="flex items-start justify-between gap-3 text-fg-muted">
                <span>{rec.text}</span>
                {rec.approval && (
                  <Badge tone="amber" className="shrink-0">
                    <ShieldAlert className="size-3" aria-hidden /> Needs approval
                  </Badge>
                )}
              </li>
            ))}
          </ul>
        </div>

        <div className="flex items-center gap-2 border-t border-line pt-4 text-xs text-fg-subtle">
          <ClipboardCheck className="size-3.5" aria-hidden />
          Awaiting human approval. Approving creates a ticket; it never runs these actions.
        </div>
      </div>
      <figcaption id="sample-report-caption" className="border-t border-line bg-surface-2 px-4 py-2.5 text-xs text-fg-subtle">
        Excerpt of a real report from OpsPilot&apos;s end-to-end evaluation, generated on fictional ShopKart demo data
        (6 LLM calls, 13,898 tokens, 46 s). Not a live result.
      </figcaption>
    </figure>
  );
}
