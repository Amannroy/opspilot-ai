"""The LangGraph investigation workflow.

    START -> supervisor -> log_analysis -> supervisor -> knowledge -> supervisor
          -> diagnostic -> supervisor -> resolution -> supervisor -> END

The supervisor node (rules in supervisor.py) picks the next agent through a conditional
edge; every agent node returns to the supervisor. Each agent runs at most once, so the
graph cannot loop (a recursion limit is set as a second safety net).

The state carries the prepared (validated, redacted) input and each agent's validated
result. Agents pass findings forward: the Log Agent's summary and hypotheses feed the
Knowledge Agent's search query and the Diagnostic Agent's context; the Resolution Agent
receives everything. An unexpected exception inside one agent is caught in its node and
recorded as that agent's failure, so the other agents still run (partial results).

`run_investigation()` never raises for agent or LLM failures. It always returns a report.
"""

import logging
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.diagnostic_agent import DiagnosticAgentResult, run_diagnostic_agent
from app.agents.knowledge_agent import KnowledgeAgentResult, run_knowledge_agent
from app.agents.log_agent import LogAgentResult, run_log_agent
from app.agents.schemas import ReportConflict
from app.core.logs import log_crash
from app.agents.resolution_agent import (
    EvidenceCatalog,
    ResolutionResult,
    build_catalog,
    data_notice,
    detect_conflicts,
    fallback_draft,
    merge_conflicts,
    normalise_id,
    run_resolution_agent,
)
from app.llm.budget import BudgetedLLM
from app.mcp_client import MCPDiagnosticsClient
from app.rag.store import KnowledgeBase
from app.schemas.report import AgentRun, InvestigationReport, ReportUsage
from app.services.input_preparation import PreparedInput
from app.workflow.supervisor import FINISH, decide_next

logger = logging.getLogger("opspilot.workflow")

MAX_WARNINGS = 30
INTERNAL_ERROR = "Unexpected internal error in this agent; the other agents continued."


@dataclass
class WorkflowDeps:
    llm: BudgetedLLM
    knowledge_base: Callable[[], KnowledgeBase]  # called only if the Knowledge Agent runs
    mcp_factory: Callable[[], MCPDiagnosticsClient] = MCPDiagnosticsClient


class InvestigationState(TypedDict, total=False):
    prepared: PreparedInput
    log: LogAgentResult | None
    knowledge: KnowledgeAgentResult | None
    diagnostic: DiagnosticAgentResult | None
    resolution: ResolutionResult | None
    report: InvestigationReport | None
    visited: Annotated[list[str], operator.add]  # agents already run or skipped
    runs: Annotated[list[AgentRun], operator.add]  # audit trail, in order
    route: Annotated[list[str], operator.add]  # supervisor decisions, for the report
    next: str


# ---------- Agent run summaries (what the UI shows per agent) ----------


def _log_run(r: LogAgentResult) -> AgentRun:
    return AgentRun(
        agent="log_analysis", status=r.status, reason=r.error, model=r.model, total_tokens=r.total_tokens,
        latency_seconds=r.latency_seconds,
        details={"lines_sent": r.lines_sent, "lines_total": r.lines_total, "retries": r.retry_reasons},
    )


def _knowledge_run(r: KnowledgeAgentResult) -> AgentRun:
    return AgentRun(
        agent="knowledge", status=r.status, reason=r.error, model=r.model, total_tokens=r.total_tokens,
        latency_seconds=round(r.latency_seconds + r.retrieval_ms / 1000, 2),
        details={
            "sources": [{"id": s.chunk_id, "runbook": s.runbook_id, "score": round(s.score, 3)} for s in r.sources],
            "best_score": r.best_score, "retries": r.retry_reasons, "knowledge_source": r.knowledge_source,
        },
    )


def _diagnostic_run(r: DiagnosticAgentResult) -> AgentRun:
    return AgentRun(
        agent="diagnostic", status=r.status, reason=r.error, model=r.model, total_tokens=r.total_tokens,
        latency_seconds=r.latency_seconds,
        details={
            "tool_calls": [
                {"id": e.id, "tool": e.tool, "arguments": e.arguments, "ok": e.ok, "data_source": e.data_source,
                 "elapsed_ms": e.elapsed_ms, "error": e.error}
                for e in r.evidence
            ],
            "rejected_calls": [c.model_dump() for c in r.rejected_calls],
            "tool_steps": r.tool_steps, "stop_reason": r.stop_reason, "evidence_label": r.evidence_label,
            "retries": r.retry_reasons,
        },
    )


# ---------- Graph ----------


def build_graph(deps: WorkflowDeps):  # noqa: ANN201 (LangGraph's compiled type is internal)
    llm = deps.llm

    def supervisor(state: InvestigationState) -> dict:
        decision = decide_next(state.get("visited", []), state["prepared"], llm.remaining_tokens(), llm.remaining_seconds())
        skipped_runs = [AgentRun(agent=agent, status="skipped", reason=reason) for agent, reason in decision.skipped]
        route = [f"skip {agent}: {reason}" for agent, reason in decision.skipped] + [f"next: {decision.next} ({decision.reason})"]
        return {"visited": [a for a, _ in decision.skipped], "runs": skipped_runs, "route": route, "next": decision.next}

    def guarded(name: str, body: Callable[[InvestigationState], dict]) -> Callable[[InvestigationState], dict]:
        def node(state: InvestigationState) -> dict:
            try:
                update = body(state)
            except Exception as error:  # one broken agent must not sink the whole investigation
                log_crash(logger, "agent node crashed", error, agent=name)  # type + code locations only
                update = {"runs": [AgentRun(agent=name, status="failed", reason=INTERNAL_ERROR)]}
            return {**update, "visited": [name]}

        return node

    def log_node(state: InvestigationState) -> dict:
        result = run_log_agent(state["prepared"], llm)
        return {"log": result, "runs": [_log_run(result)]}

    def knowledge_node(state: InvestigationState) -> dict:
        result = run_knowledge_agent(state["prepared"], state.get("log"), llm, deps.knowledge_base())
        return {"knowledge": result, "runs": [_knowledge_run(result)]}

    def diagnostic_node(state: InvestigationState) -> dict:
        result = run_diagnostic_agent(state["prepared"], state.get("log"), llm, deps.mcp_factory)
        return {"diagnostic": result, "runs": [_diagnostic_run(result)]}

    def resolution_node(state: InvestigationState) -> dict:
        prepared, log, knowledge, diagnostic = state["prepared"], state.get("log"), state.get("knowledge"), state.get("diagnostic")
        catalog = build_catalog(prepared, log, knowledge, diagnostic)
        conflicts = detect_conflicts(log, knowledge, diagnostic)
        result = run_resolution_agent(prepared, log, knowledge, diagnostic, catalog, conflicts, llm)
        run = AgentRun(
            agent="resolution", status=result.status, reason=result.reason, model=result.model,
            total_tokens=result.total_tokens, latency_seconds=result.latency_seconds,
            details={"retries": result.retry_reasons, "evidence_items_available": len(catalog.items)},
        )
        report = _assemble_report(state, result, catalog, conflicts, [*state.get("runs", []), run])
        return {"resolution": result, "runs": [run], "report": report}

    graph = StateGraph(InvestigationState)
    graph.add_node("supervisor", supervisor)
    graph.add_node("log_analysis", guarded("log_analysis", log_node))
    graph.add_node("knowledge", guarded("knowledge", knowledge_node))
    graph.add_node("diagnostic", guarded("diagnostic", diagnostic_node))
    graph.add_node("resolution", guarded("resolution", resolution_node))
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        lambda state: state["next"],
        {"log_analysis": "log_analysis", "knowledge": "knowledge", "diagnostic": "diagnostic",
         "resolution": "resolution", FINISH: END},
    )
    for agent in ("log_analysis", "knowledge", "diagnostic", "resolution"):
        graph.add_edge(agent, "supervisor")
    return graph.compile()


# ---------- Report assembly ----------


def _assemble_report(
    state: InvestigationState, result: ResolutionResult, catalog: EvidenceCatalog, conflicts: list[ReportConflict], runs: list[AgentRun]
) -> InvestigationReport:
    log, knowledge, diagnostic = state.get("log"), state.get("knowledge"), state.get("diagnostic")
    if result.status == "completed" and result.draft is not None:
        draft, generated_by = result.draft, "resolution_agent"
    else:
        draft, generated_by = fallback_draft(log, knowledge, diagnostic, catalog, result.reason or "synthesis unavailable"), "fallback"

    # Deterministic conflicts first, then the model's own minus rephrasings of ones already listed.
    all_conflicts, duplicate_conflicts = merge_conflicts(conflicts, draft.conflicts)

    cited: list[str] = []
    for item in [*draft.confirmed_facts, *draft.hypotheses, *draft.recommendations, *all_conflicts]:
        for raw in item.evidence_ids:
            evidence_id = normalise_id(raw)
            if evidence_id in catalog.items and evidence_id not in cited:
                cited.append(evidence_id)

    warnings: list[str] = []
    for name, r in (("Log analysis", log), ("Runbook knowledge", knowledge), ("Diagnostic tools", diagnostic)):
        if r is not None:
            warnings += [f"{name}: {w}" for w in [*r.citation_issues, *r.consistency_warnings]]
    warnings += [f"Resolution: {w}" for w in result.warnings]
    warnings += [f"Resolution: removed a conflict that repeats one already listed: {d[:160]!r}" for d in duplicate_conflicts]
    if generated_by == "fallback":
        warnings.append(f"Resolution: fallback report used ({result.reason}).")

    return InvestigationReport(
        generated_by=generated_by,
        summary=draft.summary,
        data_notice=data_notice(state["prepared"]),
        evidence_sufficient=draft.evidence_sufficient,
        suggested_priority=draft.suggested_priority if generated_by == "resolution_agent" else None,
        confirmed_facts=draft.confirmed_facts,
        hypotheses=draft.hypotheses,
        recommendations=draft.recommendations,
        conflicts=all_conflicts,
        missing_information=draft.missing_information,
        evidence=[catalog.items[i] for i in cited],
        suspicious_inputs=catalog.suspicious[:10],
        warnings=warnings[:MAX_WARNINGS],
        agents=runs,
        route=list(state.get("route", [])),
        usage=ReportUsage(),  # filled in by run_investigation from the budget wrapper
    )


def run_investigation(prepared: PreparedInput, deps: WorkflowDeps) -> InvestigationReport:
    started = time.perf_counter()
    final = build_graph(deps).invoke({"prepared": prepared, "visited": [], "runs": [], "route": []}, {"recursion_limit": 20})
    report: InvestigationReport | None = final.get("report")
    if report is None:  # the resolution node itself crashed: still return a truthful report
        report = InvestigationReport(
            generated_by="fallback", summary="The report could not be assembled because of an internal error.",
            data_notice=data_notice(prepared), evidence_sufficient=False, suggested_priority=None,
            confirmed_facts=[], hypotheses=[], recommendations=[], conflicts=[], missing_information=[],
            evidence=[], suspicious_inputs=[], warnings=["Resolution: internal error while assembling the report."],
            agents=final.get("runs", []), usage=ReportUsage(),
        )
    llm = deps.llm
    report.usage = ReportUsage(
        input_tokens=llm.input_tokens, output_tokens=llm.output_tokens, total_tokens=llm.used_tokens,
        llm_calls=llm.calls, latency_seconds=round(time.perf_counter() - started, 2),
    )
    return report


def investigation_failed(report: InvestigationReport) -> str | None:
    """A truthful failure reason when no evidence-gathering agent produced anything, else None."""
    gathering = [r for r in report.agents if r.agent != "resolution"]
    if any(r.status in ("completed", "insufficient") for r in gathering):
        return None
    reasons = "; ".join(f"{r.agent}: {r.reason}" for r in gathering if r.status == "failed" and r.reason)
    return f"No agent could complete the investigation. {reasons}".strip()
