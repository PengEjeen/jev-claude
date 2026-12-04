#!/usr/bin/env bash
set -euo pipefail

if [[ "${JEV_CODEX_DISABLED:-0}" == 1 ]]; then
    printf '%s\n' 'JEV Codex routing is disabled.' >&2
    exit 1
fi

case "${1:-}" in
    verify)
        sandbox=read-only
        instructions='Independently verify this task against the stated requirements and current checkout. Inspect the relevant diff and run authorized checks where the sandbox permits. Report findings with file references, evidence and any checks that could not run.'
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

task=$(cat)
if [[ -z "${task//[[:space:]]/}" ]]; then
    printf '%s\n' 'Pass the task on stdin.' >&2
    exit 2
fi

result_args=()
if [[ -n "${JEV_CODEX_RESULT_FILE:-}" ]]; then
    result_args+=(--output-last-message "$JEV_CODEX_RESULT_FILE")
fi
printf '%s\n' "$task" | codex -a never exec --sandbox "$sandbox" --color never "${result_args[@]}" "$instructions"
