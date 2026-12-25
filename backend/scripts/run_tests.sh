#!/usr/bin/env bash
# Run the test suite, keep the COMPLETE output, and exit with pytest's real status.
#
#   bash scripts/run_tests.sh                 # full suite
#   bash scripts/run_tests.sh tests/test_mcp.py -k slow
#
# Output: backend/.test-logs/<timestamp>.log (full text, including every failure's
# traceback) and <timestamp>.xml (JUnit, one entry per test). The folder is git-ignored.
# Use it before any commit:  bash scripts/run_tests.sh && git commit ...
# `set -o pipefail` makes the pipeline fail when pytest fails, even though the output
# is piped through `tee` (piping into `tail` without pipefail is what hid a failure once).
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p .test-logs
stamp="$(date +%Y%m%d-%H%M%S)-$$"
log=".test-logs/${stamp}.log"

uv run pytest -ra --durations=10 --junitxml=".test-logs/${stamp}.xml" "$@" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
echo "pytest exit status: ${status} (full log: backend/${log})"
exit "$status"
