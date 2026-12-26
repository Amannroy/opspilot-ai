export function cn(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(" ");
}

export function formatDateTime(iso: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
}

export function formatRelative(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((now - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return formatDateTime(iso);
}

export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}

export function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const AGENT_LABELS: Record<string, string> = {
  log_analysis: "Log Analysis Agent",
  knowledge: "Knowledge Agent (RAG)",
  diagnostic: "Diagnostic Agent (MCP tools)",
  resolution: "Resolution Agent",
};

/** A short title for an investigation in lists. */
export function investigationTitle(inv: { report: { summary: string } | null; description: string }): string {
  const text = inv.report?.summary || inv.description;
  return text.length > 140 ? `${text.slice(0, 137)}…` : text;
}
