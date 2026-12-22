#!/usr/bin/env bash
# Terminal-Bench 2.1 subset, solo Claude Code (jev-off) vs JEV (jev-on), same model and tasks.
# Usage: eval/harbor/run-tb21.sh <n-tasks> <attempts> [arm...]   e.g.  run-tb21.sh 1 1 jev-off  (smoke)
# Needs: docker reachable from WSL, ~/.jev-harbor.env with CLAUDE_CODE_OAUTH_TOKEN=..., harbor on PATH.
set -euo pipefail
cd "$(dirname "$0")/../.."
n_tasks=${1:-6}
attempts=${2:-1}
shift 2 || true
arms=("$@")
[ ${#arms[@]} -gt 0 ] || arms=(jev-off jev-on)
model=${JEV_HARBOR_MODEL:-anthropic/claude-opus-5-6}
env_file=${JEV_HARBOR_ENV:-$HOME/.jev-harbor.env}
out=${JEV_HARBOR_OUT:-/tmp/jev-harbor-jobs}

docker info >/dev/null 2>&1 || { echo "docker is not reachable from WSL" >&2; exit 2; }
[ -r "$env_file" ] || { echo "missing $env_file (CLAUDE_CODE_OAUTH_TOKEN=...)" >&2; exit 2; }

tasks=()
while read -r name _; do
  [[ -z "$name" || "$name" == \#* ]] && continue
  tasks+=(-i "terminal-bench/$name")
  [ $(( ${#tasks[@]} / 2 )) -ge "$n_tasks" ] && break
done < eval/harbor/tasks-tb21.txt

for arm in "${arms[@]}"; do
  PYTHONPATH=. harbor run -d terminal-bench/terminal-bench-2-1 "${tasks[@]}" \
    -k "$attempts" -n "${JEV_HARBOR_CONCURRENCY:-2}" -m "$model" --agent-setup-timeout-multiplier 4 \
    -a eval.harbor.jev_agent:JevClaudeCode --ak "arm=$arm" \
    --env-file "$env_file" -o "$out" --job-name "tb21-$arm-$(date +%m%d-%H%M)"
done
