"""Token-budget log selection keeps the important lines and their original IDs."""

from app.agents.log_selection import estimate_tokens, format_selection, importance, select_lines
from app.safety.untrusted import LogLine, number_lines


def make_log(n_info: int = 300) -> list[LogLine]:
    lines = ["2026-12-18T13:40:00Z INFO deploy: version v2.14.0 rolled out"]
    lines += [f"2026-12-18T13:{i % 60:02d}:00Z INFO GET /api/v1/products/{i} 200 in {20 + i}ms" for i in range(n_info)]
    lines += [
        "2026-12-18T14:05:00Z INFO request received trace=abc123",
        "2026-12-18T14:05:12Z ERROR payment-service TimeoutError: QueuePool limit of size 20 reached",
        "2026-12-18T14:05:13Z INFO request finished trace=abc123",
    ]
    lines += [f"2026-12-18T14:06:{i:02d}Z WARN pool usage high in_use=20/20 waiting={i}" for i in range(10)]
    lines += ["2026-12-18T14:10:00Z INFO draining connections", "2026-12-18T14:10:05Z INFO shutting down"]
    return number_lines(lines)


def test_small_logs_are_sent_completely():
    lines = number_lines(["a INFO one", "", "b ERROR two"])
    selection = select_lines(lines, token_budget=1000)
    assert selection.lines == lines and selection.omitted == 0
    assert format_selection(selection) == "[L1] a INFO one\n[L3] b ERROR two"  # no false 'omitted' marker for blank L2


def test_large_logs_fit_the_budget_and_keep_original_ids():
    lines = make_log()
    selection = select_lines(lines, token_budget=300)

    assert selection.estimated_tokens <= 300
    assert 0 < len(selection.lines) < len(lines)
    assert [l.number for l in selection.lines] == sorted(l.number for l in selection.lines)  # original order
    originals = {l.id: l.text for l in lines}
    assert all(originals[l.id] == l.text for l in selection.lines)  # IDs still point at the same text


def test_errors_with_context_and_edges_are_kept():
    lines = make_log()
    selected = {l.text for l in select_lines(lines, token_budget=300).lines}
    error_index = next(i for i, l in enumerate(lines) if "ERROR" in l.text)

    assert lines[error_index].text in selected
    assert lines[error_index - 1].text in selected and lines[error_index + 1].text in selected  # context
    assert lines[0].text in selected and lines[-1].text in selected  # time window (deploy, shutdown)


def test_near_duplicate_lines_are_limited():
    lines = make_log()
    selected = select_lines(lines, token_budget=300).lines
    assert sum("pool usage high" in l.text for l in selected) == 2


def test_omitted_markers_show_real_gaps():
    selection = select_lines(make_log(), token_budget=300)
    rendered = format_selection(selection)
    assert "lines omitted]" in rendered
    omitted_total = sum(int(part.split("[")[1].split(" ")[0]) for part in rendered.splitlines() if "lines omitted" in part)
    assert omitted_total == selection.omitted


def test_importance_ranking():
    scores = [importance(LogLine("L1", 1, t)) for t in ("x ERROR boom", "x WARN slow", "x INFO connection refused", "x INFO ok")]
    assert scores == [3, 2, 1, 0]


def test_token_estimate_is_roughly_four_chars_per_token():
    assert estimate_tokens("a" * 400) == 100
