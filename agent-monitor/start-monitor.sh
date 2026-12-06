#!/usr/bin/env bash
# Usage: start-monitor.sh up|down|status [-- daemon args]   (npm run up / down)
# `up` starts supervisor.py, a small watchdog that runs server.py (port 8765) and planning_daemon.py and restarts either on
# crash with exponential backoff (cap 60 s), giving up loudly after repeated rapid crashes. Everything is tracked by pidfiles
# under the state dir; processes are only ever signalled by pid after checking they are ours (never pkill).
# up/down are serialized by a lock, so two `up` at once, or `down` during startup, cannot race.
set -euo pipefail

monitor_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/jev-agent-monitor"
mkdir -p "$state_dir"
chmod 700 "$state_dir"
py=${JEV_PYTHON:-python3}

alive() {  # alive PIDFILE SCRIPT -> true only if the pid is a python process running SCRIPT from this directory
    local pid args=()
    pid=$(cat "$1" 2>/dev/null) || return 1
    [[ $pid =~ ^[0-9]+$ ]] || return 1
    mapfile -d '' -t args < "/proc/$pid/cmdline" 2>/dev/null || return 1
    [[ ${#args[@]} -ge 2 && ${args[1]##*/} == "$2" && "$(readlink "/proc/$pid/cwd" 2>/dev/null)" == "$monitor_dir" ]]
}

stop() {  # stop NAME SCRIPT [WAIT_SECONDS]
    local pidfile="$state_dir/$1.pid" waited=${3:-10} pid
    if ! alive "$pidfile" "$2"; then
        rm -f -- "$pidfile"
        printf '%s not running\n' "$1"
        return 0
    fi
    pid=$(cat "$pidfile")
    kill -TERM "$pid" 2>/dev/null || true
    for _ in $(seq 1 $((waited * 5))); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.2
    done
    if kill -0 "$pid" 2>/dev/null; then
        printf '%s (pid %s) did not stop within %ss; left running\n' "$1" "$pid" "$waited" >&2
        return 1
    fi
    rm -f -- "$pidfile"
    printf '%s stopped\n' "$1"
}

up() {
    if alive "$state_dir/watchdog.pid" supervisor.py; then
        printf 'watchdog already running (pid %s)\n' "$(cat "$state_dir/watchdog.pid")"
        return 0
    fi
    # No watchdog but a leftover child (e.g. the watchdog was killed -9): stop it so the new watchdog can own the port/lock.
    stop daemon planning_daemon.py 45 >/dev/null || true
    stop server server.py 10 >/dev/null || true
    rm -f -- "$state_dir/watchdog.pid"
    cd "$monitor_dir"
    # fd 9 (the lock) is closed for the child, otherwise the watchdog would hold the lock for its whole life.
    setsid nohup "$py" supervisor.py --state-dir "$state_dir" --port "${JEV_MONITOR_PORT:-8765}" -- "$@" \
        >> "$state_dir/supervisor.log" 2>&1 < /dev/null 9>&- &
    local ok=0
    for _ in $(seq 1 $((${JEV_UP_WAIT:-10} * 5))); do
        if alive "$state_dir/watchdog.pid" supervisor.py && alive "$state_dir/server.pid" server.py && alive "$state_dir/daemon.pid" planning_daemon.py; then
            ok=1
            break
        fi
        sleep 0.2
    done
    if [[ $ok == 1 ]]; then
        printf 'watchdog started (pid %s); server pid %s, daemon pid %s; logs in %s\n' "$(cat "$state_dir/watchdog.pid")" \
            "$(cat "$state_dir/server.pid")" "$(cat "$state_dir/daemon.pid")" "$state_dir"
    else
        printf 'start did not complete within ${JEV_UP_WAIT:-10}s; see %s/supervisor.log\n' "$state_dir" >&2
        return 1
    fi
}

down() {
    local rc=0
    stop watchdog supervisor.py 60 || rc=1       # the watchdog stops its children (daemon needs up to ~45 s to wind down)
    stop daemon planning_daemon.py 45 || rc=1    # leftovers only (e.g. a previous run without a watchdog)
    stop server server.py 10 || rc=1
    return $rc
}

status() {
    local pair name script
    for pair in watchdog:supervisor.py server:server.py daemon:planning_daemon.py; do
        name=${pair%%:*}
        script=${pair#*:}
        if alive "$state_dir/$name.pid" "$script"; then printf '%s running (pid %s)\n' "$name" "$(cat "$state_dir/$name.pid")"; else printf '%s stopped\n' "$name"; fi
    done
    if [[ -s "$state_dir/supervisor.failed" ]]; then printf 'GAVE UP restarting: %s\n' "$(cat "$state_dir/supervisor.failed")"; fi
}

case "${1:-}" in
    up|down)
        command=$1
        shift
        [[ ${1:-} == -- ]] && shift
        exec 9> "$state_dir/monitor.lock"
        flock -w 120 9 || { printf 'another start-monitor.sh is busy (lock held >120s)\n' >&2; exit 1; }
        "$command" "$@" ;;
    status) status ;;
    *) printf 'Usage: %s up|down|status [-- daemon args]\n' "$0" >&2; exit 2 ;;
esac
