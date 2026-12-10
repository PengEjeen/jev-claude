#!/usr/bin/env bash
set -euo pipefail

if [[ "${JEV_CODEX_DISABLED:-0}" == 1 ]]; then
    printf '%s\n' 'JEV Codex routing is disabled.' >&2
    exit 1
fi

case "${1:-}" in
    verify)
        sandbox=read-only
        instructions='Independently verify this task against the stated requirements and current checkout. Inspect the relevant diff and run authorized checks where the sandbox permits. Report findings with file references, evidence and any checks that could not run. End your reply with a final line that is exactly `VERDICT: PASS` (the requirements are met) or exactly `VERDICT: FAIL` (anything is unmet or broken). Write nothing after that line.'
        ;;
    fix)
        sandbox=workspace-write
        instructions='Reproduce the reported failure, make a focused fix within the requested scope, preserve existing changes, and rerun the relevant checks. Report the cause, changes and actual results.'
        ;;
    *)
        printf 'Usage: %s {verify|fix} < task.txt\n' "$0" >&2
        exit 2
        ;;
esac

if ! command -v codex >/dev/null; then
    printf '%s\n' 'Codex CLI is required for JEV Codex tasks.' >&2
    exit 127
fi

if ! command -v python3 >/dev/null; then
    printf '%s\n' 'python3 is required for JEV Codex tasks.' >&2
    exit 127
fi

task=$(cat)
if [[ -z "${task//[[:space:]]/}" ]]; then
    printf '%s\n' 'Pass the task on stdin.' >&2
    exit 2
fi

result_file=${JEV_CODEX_RESULT_FILE:-}
if [[ $1 == verify && -z $result_file ]]; then
    result_file=$(mktemp)
    trap 'rm -f -- "$result_file"' EXIT
fi
result_args=()
if [[ -n $result_file ]]; then
    # A verdict left over from an earlier run must not count for this one.
    : > "$result_file"
    result_args+=(--output-last-message "$result_file")
fi

# --foreground keeps Codex in the caller's process group, so a caller that kills the group
# takes Codex with it. timeout then signals only its direct child, so that child is a
# supervisor that stops everything Codex started. See codex-tree.py for how and its limits.
tree=$(dirname -- "${BASH_SOURCE[0]}")/codex-tree.py

limit=${JEV_CODEX_TIMEOUT:-900}
status=0
printf '%s\n' "$task" | timeout --foreground --kill-after=10 "$limit" python3 -I "$tree" \
    codex -a never exec --sandbox "$sandbox" --color never "${result_args[@]}" "$instructions" || status=$?
if (( status == 124 )); then
    printf 'Codex timed out after %s seconds.\n' "$limit" >&2
fi
if [[ $1 != verify ]]; then
    exit "$status"
fi
if (( status != 0 )); then
    # 3 and 4 are this script's verdict codes; Codex failing with them is an ordinary failure.
    if (( status == 3 || status == 4 )); then status=1; fi
    exit "$status"
fi

verdict=$(awk 'NF { sub(/[[:space:]]+$/, ""); line = $0 } END { print line }' "$result_file")
case "$verdict" in
    'VERDICT: PASS') exit 0 ;;
    'VERDICT: FAIL') exit 3 ;;
    *)
        printf '%s\n' 'Codex did not end its reply with a verdict.' >&2
        exit 4
        ;;
esac
