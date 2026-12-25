"""Investigation routes: create (runs in the background), list and read, with ownership checks.

POST returns 202 immediately with status "running"; the LangGraph workflow then runs in a
background thread of this same process (no queue, no extra service). A full investigation
takes about 1-3 minutes on the Groq free plan (per-minute token limit), longer than the
120 s proxy timeout of the hosting setup, so the client polls GET /investigations/{id}.

Approving creates an incident ticket RECORD (exactly one, see services/approvals.py);
rejecting records the reason and keeps the report. Neither executes any recommended action.
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_principal
from app.core.rate_limit import rate_limit
from app.db.models import Investigation
from app.db.session import get_db, get_session_factory
from app.llm.base import LLMConfigError
from app.safety.validation import MAX_LOG_BYTES, validate_upload_metadata
from app.schemas.investigation import ApproveRequest, InvestigationPublic, RejectRequest
from app.services.approvals import approve_investigation, reject_investigation
from app.services.access import get_owned_investigation, list_owned_investigations
from app.services.input_preparation import prepare_investigation_input
from app.services.investigations import (
    RunnerDeps,
    check_quotas,
    create_investigation,
    execute_investigation,
    fail_stale_investigations,
    get_slots,
)

router = APIRouter(prefix="/investigations", tags=["investigations"])


def get_runner_deps() -> RunnerDeps:
    """Production wiring. Tests override this dependency with a mock LLM and the test database."""
    from app.llm.groq_client import GroqLLMClient
    from app.rag.store import get_knowledge_base

    return RunnerDeps(llm_factory=GroqLLMClient, session_factory=get_session_factory(), knowledge_base=get_knowledge_base)


@router.post(
    "",
    response_model=InvestigationPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("investigations", limit=5, window_seconds=600))],
)
def start_investigation(
    background_tasks: BackgroundTasks,
    description: str | None = Form(default=None),
    scenario_id: str | None = Form(default=None),
    log_text: str | None = Form(default=None),
    log_file: UploadFile | None = File(default=None),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    deps: RunnerDeps = Depends(get_runner_deps),
) -> Investigation:
    """Start an investigation from a demo scenario (guests and users) or your own logs (users only).

    multipart/form-data fields: `scenario_id`, or `description` plus optionally `log_file`
    (.txt, max 256 KB) or `log_text`. Everything goes through the Phase 3 safety layer.
    """
    # Browsers send an empty file part when no file was chosen: treat it as "no file".
    log_bytes = None
    if log_file is not None and (log_file.filename or log_file.size):
        validate_upload_metadata(log_file.filename, log_file.content_type)
        log_bytes = log_file.file.read(MAX_LOG_BYTES + 1)  # never read more than the limit + 1 byte

    # 1. Access rules, validation, redaction, line IDs (403/413/415/422 on bad input).
    prepared = prepare_investigation_input(
        principal, description=description, scenario_id=scenario_id, log_bytes=log_bytes, log_text=log_text
    )
    # 2. The LLM must be configured before anything is stored.
    try:
        llm_client = deps.llm_factory()
    except LLMConfigError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is not configured.") from None
    # 3. One investigation at a time on the 512 MB host.
    slots = get_slots()
    if not slots.try_acquire():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "OpsPilot is busy with another investigation. Please try again in a minute.",
            headers={"Retry-After": "30"},
        )
    try:
        fail_stale_investigations(db)
        check_quotas(db, principal)  # counted while holding the slot, so concurrent requests cannot both pass
        investigation = create_investigation(db, principal, prepared)
    except BaseException:
        slots.release()
        raise
    # 4. Run after the response is sent; the task releases the slot when it finishes.
    background_tasks.add_task(execute_investigation, investigation.id, prepared, llm_client, deps, slots)
    return investigation


@router.get("", response_model=list[InvestigationPublic])
def list_investigations(
    principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
) -> list[Investigation]:
    fail_stale_investigations(db)  # a RUNNING row left by a crash or restart is shown as failed
    return list_owned_investigations(db, principal)


@router.get("/{investigation_id}", response_model=InvestigationPublic)
def get_investigation(
    investigation_id: uuid.UUID,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Investigation:
    fail_stale_investigations(db)
    return get_owned_investigation(db, principal, investigation_id)


@router.post("/{investigation_id}/approve", response_model=InvestigationPublic)
def approve(
    investigation_id: uuid.UUID,
    body: ApproveRequest | None = None,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Investigation:
    """Human approval: creates one incident ticket (idempotent). Priority defaults to the AI suggestion."""
    return approve_investigation(db, principal, investigation_id, body.priority if body else None)


@router.post("/{investigation_id}/reject", response_model=InvestigationPublic)
def reject(
    investigation_id: uuid.UUID,
    body: RejectRequest,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Investigation:
    """Human rejection with a reason. The report is kept; no ticket is created."""
    return reject_investigation(db, principal, investigation_id, body.reason)
