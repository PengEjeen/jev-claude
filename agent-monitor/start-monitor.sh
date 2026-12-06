#!/usr/bin/env bash
# Usage: start-monitor.sh up|down|status   (npm run up / down)
# Starts server.py (port 8765) and planning_daemon.py detached, tracked only by pidfiles.
set -euo pipefail

monitor_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/jev-agent-monitor"
mkdir -p "$state_dir"
chmod 700 "$state_dir"

alive() {  # alive PIDFILE SCRIPT_NAME -> true only if the pid is ours (cmdline contains the script)
    local pid
    pid=$(cat "$1" 2>/dev/null) || return 1
    [[ $pid =~ ^[0-9]+$ ]] && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q -- "$2"
}

start() {  # start NAME SCRIPT ARGS...
    local name=$1 script=$2; shift 2
    local pidfile="$state_dir/$name.pid"
    if alive "$pidfile" "$script"; then
        printf '%s already running (pid %s)\n' "$name" "$(cat "$pidfile")"
        return
    fi
    cd "$monitor_dir"
    setsid nohup python3 "$script" "$@" >> "$state_dir/$name.log" 2>&1 < /dev/null &
    echo $! > "$pidfile"
    sleep 1
    if alive "$pidfile" "$script"; then
        printf '%s started (pid %s), log: %s\n' "$name" "$(cat "$pidfile")" "$state_dir/$name.log"
    else
        printf '%s failed to start; see %s\n' "$name" "$state_dir/$name.log" >&2
        return 1
    fi
}

stop() {  # stop NAME SCRIPT
    local pidfile="$state_dir/$1.pid"
    if ! alive "$pidfile" "$2"; then
        printf '%s not running\n' "$1"
        rm -f -- "$pidfile"
        return
    fi
    local pid
    pid=$(cat "$pidfile")
    kill -TERM "$pid"
    for _ in $(seq 1 50); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.2
    done
    if kill -0 "$pid" 2>/dev/null; then
        printf '%s (pid %s) did not stop within 10s; left running\n' "$1" "$pid" >&2
        return 1
    fi
    rm -f -- "$pidfile"
    printf '%s stopped\n' "$1"
}

case "${1:-}" in
    up)
        rc=0
        start server server.py --port "${JEV_MONITOR_PORT:-8765}" || rc=1
        start daemon planning_daemon.py "${@:2}" || rc=1
        exit $rc ;;
    down)
        rc=0
        stop daemon planning_daemon.py || rc=1
        stop server server.py || rc=1
        exit $rc ;;
    status)
        for pair in server:server.py daemon:planning_daemon.py; do
            if alive "$state_dir/${pair%%:*}.pid" "${pair#*:}"; then printf '%s running (pid %s)\n' "${pair%%:*}" "$(cat "$state_dir/${pair%%:*}.pid")"; else printf '%s stopped\n' "${pair%%:*}"; fi
        done ;;
    *) printf 'Usage: %s up|down|status\n' "$0" >&2; exit 2 ;;
esac
