"""Turn raw request input into safe, prepared input for an investigation.

Order of operations (every investigation goes through exactly this path):
1. Access rules  - guests: predefined scenario only, no uploads, no free-text description.
2. Validation    - description and logs (size, lines, encoding, binary, invisible chars).
3. Redaction     - best-effort removal of secrets from description AND logs.
4. Line IDs      - stable L1, L2, ... identifiers for evidence citations.

Only the prepared (redacted) result leaves this function. Raw input is never logged,
and only the redacted description is meant to be stored in the database; log lines
stay in memory for the investigation and are not persisted (only cited excerpts will be).
"""

import logging
from dataclasses import dataclass, field
from typing import Literal

from fastapi import HTTPException, status

from app.api.deps import Principal
from app.fixtures import get_scenario, load_scenario_logs
from app.safety.redaction import redact
from app.safety.untrusted import LogLine, number_lines
from app.safety.validation import decode_log_bytes, validate_description, validate_log_text
from app.services.access import ensure_scenario_allowed

logger = logging.getLogger("opspilot.input")


@dataclass(frozen=True)
class PreparedInput:
    description: str  # cleaned + redacted; the only form that may be stored
    scenario_id: str | None
    log_lines: list[LogLine]
    log_source: Literal["demo_scenario", "user_upload", "none"]
    # Evidence label: demo logs are simulated; uploads are user-provided (not verified by us).
    data_source: Literal["simulated", "user_provided", "none"]
    redaction_counts: dict[str, int] = field(default_factory=dict)


def prepare_investigation_input(
    principal: Principal,
    *,
    description: str | None,
    scenario_id: str | None,
    log_bytes: bytes | None = None,
    log_text: str | None = None,
) -> PreparedInput:
    has_custom_logs = log_bytes is not None or bool(log_text and log_text.strip())

    # 1. Access rules (raises 403/422). Checked BEFORE reading any content.
    ensure_scenario_allowed(principal, scenario_id, has_custom_logs)
    if log_bytes is not None and log_text and log_text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload a log file or paste logs, not both.")
    if scenario_id is not None and has_custom_logs:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose either a demo scenario or your own logs, not both.")

    if scenario_id is not None:
        scenario = get_scenario(scenario_id)
        # Guests never send free text to the AI: their description is the scenario's own.
        if principal.is_guest or not (description and description.strip()):
            description = scenario.description

    # 2. Validation
    clean_description = validate_description(description or "")
    if scenario_id is not None:
        raw_logs, log_source, data_source = load_scenario_logs(scenario_id), "demo_scenario", "simulated"
    elif log_bytes is not None:
        raw_logs, log_source, data_source = decode_log_bytes(log_bytes), "user_upload", "user_provided"
    elif has_custom_logs:
        raw_logs, log_source, data_source = log_text or "", "user_upload", "user_provided"
    else:
        raw_logs, log_source, data_source = None, "none", "none"
    lines = validate_log_text(raw_logs) if raw_logs is not None else []

    # 3. Redaction (whole text at once, so multi-line private keys are caught; line count is preserved)
    redacted_description = redact(clean_description)
    redacted_logs = redact("\n".join(lines))
    counts = dict(redacted_description.counts)
    for name, n in redacted_logs.counts.items():
        counts[name] = counts.get(name, 0) + n

    # 4. Stable line IDs
    log_lines = number_lines(redacted_logs.text.split("\n")) if lines else []

    # Log only sizes and counts — never descriptions, log content or secret values.
    logger.info(
        "investigation input prepared",
        extra={
            "principal_kind": principal.kind,
            "log_source": log_source,
            "log_line_count": len(log_lines),
            "description_chars": len(redacted_description.text),
            "redaction_counts": counts,
        },
    )
    return PreparedInput(
        description=redacted_description.text,
        scenario_id=scenario_id,
        log_lines=log_lines,
        log_source=log_source,
        data_source=data_source,
        redaction_counts=counts,
    )
