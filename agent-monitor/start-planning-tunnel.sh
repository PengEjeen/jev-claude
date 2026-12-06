#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ! $1 =~ ^tunnel_([a-z0-9]{4}_)?[a-z0-9]{32}$ || ( $# -eq 2 && $2 != --check ) ]]; then
    printf 'Usage: %s TUNNEL_ID [--check]\n' "$0" >&2
    exit 2
fi

monitor_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$monitor_dir")
# The mcp package needs Python >= 3.10 (the default python3 may be older, e.g. a conda env).
# Prefer the optional venv, then the first interpreter on PATH that already imports mcp.
venv_python="${XDG_DATA_HOME:-$HOME/.local/share}/jev-agent-monitor/venv/bin/python"
python_bin=
for candidate in "$venv_python" python3.13 python3.12 python3.11 python3.10 python3; do
    resolved=$(command -v "$candidate" 2>/dev/null) || continue
    if "$resolved" -c 'from mcp.server.fastmcp import FastMCP' 2>/dev/null; then python_bin=$resolved; break; fi
done
if [[ -z $python_bin ]]; then
    for candidate in python3.13 python3.12 python3.11 python3.10; do
        python_bin=$(command -v "$candidate" 2>/dev/null) && break
    done
    if [[ -z $python_bin ]]; then
        printf 'Python 3.10+ is required for the mcp package. Install it, or create a venv at %s\n' "$venv_python" >&2
        exit 1
    fi
    "$python_bin" -m pip install --user -r "$monitor_dir/requirements-planning.txt"
fi

if ! client=$(command -v tunnel-client); then
    version=v0.0.22
    case "$(uname -m)" in
        x86_64)
            arch=amd64
            checksum=6705617905a007c3985e97833d809d451777ad6288d64d5fcbc08295db644f60
            ;;
        aarch64)
            arch=arm64
            checksum=cc2a577822ff9496ceca7e4e1d414f6e217f4a3bbd3e2e0a10773b5656f21661
            ;;
        *) printf 'Install tunnel-client for this architecture first.\n' >&2; exit 1 ;;
    esac
    bin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/jev-agent-monitor/tunnel-client/$version"
    client="$bin_dir/tunnel-client"
    if [[ ! -x "$client" ]]; then
        work_dir=$(mktemp -d)
        trap 'rm -rf -- "$work_dir"' EXIT
        archive="$work_dir/tunnel-client.zip"
        curl --fail --location --silent --show-error \
            "https://github.com/openai/tunnel-client/releases/download/$version/tunnel-client-$version-linux-$arch.zip" \
            -o "$archive"
        printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --status
        "$python_bin" - "$archive" "$work_dir/tunnel-client" <<'PY'
import shutil
import sys
from pathlib import PurePosixPath
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as archive:
    candidates = [name for name in archive.namelist() if PurePosixPath(name).name == 'tunnel-client']
    if len(candidates) != 1:
        raise SystemExit('Expected one tunnel-client executable in the release archive.')
    with archive.open(candidates[0]) as source, open(sys.argv[2], 'wb') as destination:
        shutil.copyfileobj(source, destination)
PY
        mkdir -p "$bin_dir"
        install -m 0755 "$work_dir/tunnel-client" "$client"
        rm -rf -- "$work_dir"
        trap - EXIT
    fi
fi

if [[ -z "${CONTROL_PLANE_API_KEY:-}" ]]; then
    read -r -s -p 'Tunnel runtime key: ' CONTROL_PLANE_API_KEY
    printf '\n' >&2
fi
if [[ -z "$CONTROL_PLANE_API_KEY" ]]; then
    printf 'A tunnel runtime key is required.\n' >&2
    exit 1
fi
export CONTROL_PLANE_API_KEY

if [[ "${2:-}" == --check ]]; then
    env -u OPENAI_ADMIN_KEY "$client" admin tunnels get "$1" >/dev/null
    printf '%s\n' 'Runtime key can read this tunnel. Polling additionally requires Tunnels Use.'
    exit 0
fi

exec "$client" run --control-plane.tunnel-id "$1" \
    --control-plane.api-key env:CONTROL_PLANE_API_KEY \
    --mcp.command "env -u CONTROL_PLANE_API_KEY -u OPENAI_API_KEY \"$python_bin\" \"$monitor_dir/planning_mcp.py\" --project \"jev-claude=$project_dir\"" \
    --health.listen-addr 127.0.0.1:8790
