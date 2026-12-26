// Mirrors the backend's Pydantic response models (backend/app/schemas/*). Keep in sync.

export type Priority = "low" | "medium" | "high" | "critical";
export type Confidence = "low" | "medium" | "high";
export type InvestigationStatus = "running" | "completed" | "failed";
export type ApprovalStatus = "pending" | "approved" | "rejected";
export type DataSource = "simulated" | "user_provided" | "live" | string;

export interface UserPublic {
  id: string;
  email: string;
  created_at: string;
}

export interface MeResponse {
  kind: "user" | "guest";
  user: UserPublic | null;
  guest: { expires_in_seconds: number; allowed: string } | null;
}

export interface Scenario {
  id: string;
  title: string;
  service: string;
  description: string;
  data_source: "simulated";
}

export interface EvidenceRef {
  id: string;
  kind: "log_line" | "runbook_excerpt" | "tool_result";
  data_source: DataSource;
  source: string;
  excerpt: string;
}

export interface AgentRun {
  agent: "log_analysis" | "knowledge" | "diagnostic" | "resolution";
  status: "completed" | "insufficient" | "skipped" | "failed" | "fallback";
  reason: string | null;
  model: string | null;
  total_tokens: number;
  latency_seconds: number;
  details: Record<string, unknown>;
}

export interface InvestigationReport {
  report_version: number;
  generated_by: "resolution_agent" | "fallback";
  summary: string;
  data_notice: string;
  evidence_sufficient: boolean;
  suggested_priority: Priority | null;
  confirmed_facts: { statement: string; evidence_ids: string[] }[];
  hypotheses: { statement: string; confidence: Confidence; evidence_ids: string[] }[];
  recommendations: { action: string; rationale: string; requires_approval: boolean; evidence_ids: string[] }[];
  conflicts: { description: string; evidence_ids: string[] }[];
  missing_information: string[];
  evidence: EvidenceRef[];
  suspicious_inputs: string[];
  warnings: string[];
  agents: AgentRun[];
  route: string[];
  usage: { input_tokens: number; output_tokens: number; total_tokens: number; llm_calls: number; latency_seconds: number };
}

export interface Ticket {
  id: string;
  title: string;
  priority: Priority;
  ai_suggested_priority: Priority | null;
  status: "open" | string;
  is_demo: boolean;
  created_at: string;
}

export interface Investigation {
  id: string;
  description: string;
  scenario_id: string | null;
  status: InvestigationStatus;
  approval_status: ApprovalStatus;
  report: InvestigationReport | null;
  error_message: string | null;
  created_at: string;
  decided_at: string | null;
  rejection_reason: string | null;
  ticket: Ticket | null;
}

export interface LiveCheckResult {
  data_source: "live";
  note: string;
  service: string;
  status: "healthy" | "degraded" | "unreachable";
  checks: Record<string, { path: string; http_status: number | null; latency_ms: number }>;
  elapsed_ms: number;
}

export const PRIORITIES: Priority[] = ["low", "medium", "high", "critical"];
