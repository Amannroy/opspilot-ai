import { CheckCircle2, CircleDashed, FlaskConical, Loader2, Radio, Upload, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/primitives";
import type { ApprovalStatus, Confidence, DataSource, InvestigationStatus, Priority } from "@/lib/types";

export function StatusBadge({ status }: { status: InvestigationStatus }) {
  if (status === "running")
    return (
      <Badge tone="accent">
        <Loader2 className="size-3 animate-spin" aria-hidden /> Running
      </Badge>
    );
  if (status === "completed")
    return (
      <Badge tone="green">
        <CheckCircle2 className="size-3" aria-hidden /> Completed
      </Badge>
    );
  return (
    <Badge tone="red">
      <XCircle className="size-3" aria-hidden /> Failed
    </Badge>
  );
}

export function ApprovalBadge({ status }: { status: ApprovalStatus }) {
  if (status === "approved") return <Badge tone="green">Approved</Badge>;
  if (status === "rejected") return <Badge tone="neutral">Rejected</Badge>;
  return (
    <Badge tone="neutral">
      <CircleDashed className="size-3" aria-hidden /> Awaiting decision
    </Badge>
  );
}

const priorityTone = { low: "neutral", medium: "sky", high: "amber", critical: "red" } as const;

export function PriorityBadge({ priority, label }: { priority: Priority; label?: string }) {
  return (
    <Badge tone={priorityTone[priority]}>
      {label ? `${label}: ` : ""}
      <span className="capitalize">{priority}</span>
    </Badge>
  );
}

const confidenceTone = { low: "neutral", medium: "sky", high: "accent" } as const;

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  return <Badge tone={confidenceTone[confidence]}>{confidence} confidence</Badge>;
}

export function DataSourceBadge({ source }: { source: DataSource }) {
  if (source === "simulated")
    return (
      <Badge tone="sky" title="Fictional ShopKart demo data, not real production evidence">
        <FlaskConical className="size-3" aria-hidden /> Simulated
      </Badge>
    );
  if (source === "live")
    return (
      <Badge tone="violet" title="Collected live from OpsPilot's controlled test service">
        <Radio className="size-3" aria-hidden /> Live
      </Badge>
    );
  return (
    <Badge tone="neutral" title="Provided by you; not verified by OpsPilot">
      <Upload className="size-3" aria-hidden /> Your data
    </Badge>
  );
}
