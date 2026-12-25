"""Token-budget-aware log line selection.

Free LLM quotas are small, so we cannot always send every line. If the logs fit the
budget, everything is sent. Otherwise we keep the most useful lines:

1. Always the first and last 2 lines (the time window, e.g. a deploy at the start).
2. Lines by importance: ERROR/FATAL > WARN > lines with incident keywords > INFO.
   Among equally important lines, more recent ones win.
3. One line of context before and after each error line.
4. Near-duplicate lines (same message, different numbers/IDs) after the first 2 are skipped.

Selected lines keep their ORIGINAL IDs (L1, L57, ...) and are shown in original order,
with "[N lines omitted]" markers so the model knows there are gaps.

Token counts are ESTIMATED (about 4 characters per token for English/log text). Good
enough for a budget; the real count is reported by the provider after each call.
"""

import re
from bisect import bisect_left
from dataclasses import dataclass, field

from app.safety.untrusted import LogLine

CHARS_PER_TOKEN = 4
EDGE_LINES = 2
MAX_DUPLICATES = 2

_ERROR = re.compile(r"\b(ERROR|FATAL|CRITICAL|PANIC|EXCEPTION|TRACEBACK)\b|Exception\b|Error:", re.IGNORECASE)
_WARN = re.compile(r"\b(WARN|WARNING)\b", re.IGNORECASE)
_KEYWORDS = re.compile(
    r"timeout|timed out|refused|failed|failure|denied|unauthori[sz]ed|forbidden|exhaust|deadlock|"
    r"out of memory|oom|killed|restart|crash|deploy|rollback|migrat|rotat|\b5\d\d\b|\b4(01|03|29)\b|slow",
    re.IGNORECASE,
)
_VARIABLE_PARTS = re.compile(r"\b[0-9a-f]{6,}\b|\d+")


@dataclass(frozen=True)
class LogSelection:
    lines: list[LogLine]  # selected lines, original order
    total_lines: int
    estimated_tokens: int
    # Line numbers of ALL supplied lines, used to count real omissions (blank lines are not omissions).
    all_numbers: tuple[int, ...] = field(default=(), repr=False)

    @property
    def omitted(self) -> int:
        return self.total_lines - len(self.lines)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def _line_cost(line: LogLine) -> int:
    return estimate_tokens(f"[{line.id}] {line.text}\n")


def importance(line: LogLine) -> int:
    if _ERROR.search(line.text):
        return 3
    if _WARN.search(line.text):
        return 2
    if _KEYWORDS.search(line.text):
        return 1
    return 0


def select_lines(lines: list[LogLine], token_budget: int) -> LogSelection:
    total_cost = sum(_line_cost(line) for line in lines)
    if total_cost <= token_budget:
        return LogSelection(list(lines), len(lines), total_cost, tuple(line.number for line in lines))

    chosen: set[int] = set()  # indexes into `lines`
    used = 0

    def take(index: int) -> bool:
        nonlocal used
        if index in chosen or not 0 <= index < len(lines):
            return True
        cost = _line_cost(lines[index])
        if used + cost > token_budget:
            return False
        chosen.add(index)
        used += cost
        return True

    for index in [*range(EDGE_LINES), *range(len(lines) - EDGE_LINES, len(lines))]:
        take(index)

    # Skip near-duplicates beyond the first few occurrences.
    seen: dict[str, int] = {}
    candidates: list[int] = []
    for index, line in enumerate(lines):
        signature = _VARIABLE_PARTS.sub("#", line.text.lower())
        seen[signature] = seen.get(signature, 0) + 1
        if seen[signature] <= MAX_DUPLICATES:
            candidates.append(index)

    # Most important first; among equals, the most recent first.
    candidates.sort(key=lambda i: (-importance(lines[i]), -i))
    for index in candidates:
        if importance(lines[index]) == 0 and used >= token_budget * 0.9:
            break
        if not take(index):
            continue
        if importance(lines[index]) == 3:  # context around errors
            take(index - 1)
            take(index + 1)

    selected = [lines[i] for i in sorted(chosen)]
    return LogSelection(selected, len(lines), used, tuple(line.number for line in lines))


def format_selection(selection: LogSelection) -> str:
    """Render selected lines as '[L12] text', with markers where lines were omitted."""
    numbers = selection.all_numbers
    out: list[str] = []
    previous_position = -1  # position in `numbers` of the previously shown line
    for line in selection.lines:
        position = bisect_left(numbers, line.number)
        skipped = position - previous_position - 1
        if skipped > 0:
            out.append(f"... [{skipped} lines omitted] ...")
        out.append(f"[{line.id}] {line.text}")
        previous_position = position
    trailing = len(numbers) - previous_position - 1
    if trailing > 0:
        out.append(f"... [{trailing} lines omitted] ...")
    return "\n".join(out)
