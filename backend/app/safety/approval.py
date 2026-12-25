"""Which suggested steps must be approved by a human before anyone does them.

OpsPilot never executes fixes. Every recommendation is advice for an engineer, and any
step that CHANGES a system (rollback, restart, config, scaling, data changes...) is marked
`requires_approval = true` by our code, whatever the model said. The rule errs on the
side of caution: a read-only step that merely mentions "change" may also be marked.
"""

import re

_SYSTEM_CHANGE = re.compile(
    r"(?i)\b(roll ?back|revert|restart|reboot|redeploy|deploy (?:a|the|new|version)|disable|pause|stop|kill|terminate|scale|increase|"
    r"decrease|raise|lower|rotate|delete|drop|purge|flush|failover|fail over|change|modify|update|set|apply|patch)\b"
)


def changes_a_system(step: str) -> bool:
    return bool(_SYSTEM_CHANGE.search(step))
