#!/usr/bin/env bash
set -euo pipefail

# The hooks escalate on repeated QA failures, so every verify run leaves its verdict in the
# router's event log. Only the checkout and the verdict: never the task text.
verdict_log=unverified
temp_result=
record_verdict() {
    # In a subshell with errors ignored: logging must never change the exit code.
    (
        umask 077
        directory=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/jev-router
        checkout=$(git rev-parse --show-toplevel || printf '%s' "$PWD")
        mkdir -p -- "$directory"
        python3 -I -c 'import datetime, json, sys
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
print(json.dumps({"event": "qa_verdict", "checkout": sys.argv[1], "verdict": sys.argv[2],
                  "timestamp": now.replace("+00:00", "Z")}))' "$checkout" "$verdict_log" >> "$directory/events.jsonl"
    ) 2>/dev/null || true
}
on_exit() {
    if [[ -n $temp_result ]]; then rm -f -- "$temp_result"; fi
    record_verdict
}
if [[ "${1:-}" == verify ]]; then
    trap on_exit EXIT
fi

if [[ "${JEV_CODEX_DISABLED:-0}" == 1 ]]; then
    printf '%s\n' 'JEV Codex routing is disabled.' >&2
    exit 1
fi

case "${1:-}" in
    verify)
        sandbox=read-only
        instructions='Independently verify this task against the stated requirements and current checkout. Inspect the relevant diff and run authorized checks where the sandbox permits. Report findings with file references, evidence and any checks that could not run. The sandbox is read-only, so say honestly whether you ran the tests: on the line just before the verdict print exactly `TESTS: ran` or `TESTS: not run (<reason>)`, and do not base a PASS on reading alone without saying so. End your reply with a final line that is exactly `VERDICT: PASS` (the requirements are met) or exactly `VERDICT: FAIL` (anything is unmet or broken). Write nothing after that line.'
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
    temp_result=$result_file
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
    'VERDICT: PASS') verdict_log=PASS; exit 0 ;;
    'VERDICT: FAIL') verdict_log=FAIL; exit 3 ;;
    *)
        printf '%s\n' 'Codex did not end its reply with a verdict.' >&2
        exit 4
        ;;
esac
