#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -eq 0 && -n ${SUDO_USER:-} ]]; then
    printf 'Run without sudo: bash %q\n' "$0" >&2
    exit 1
fi

if ! command -v wslpath >/dev/null; then
    printf '%s\n' 'This launcher requires wslpath. Run it from WSL.' >&2
    exit 1
fi

powershell=$(command -v powershell.exe || true)
if [[ -z $powershell ]]; then
    powershell=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
fi
if [[ ! -x $powershell ]]; then
    printf '%s\n' 'Windows PowerShell could not be found from this WSL session.' >&2
    exit 1
fi

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
launcher=$(wslpath -w "$script_dir/start-desktop-control.ps1")
exec "$powershell" -NoProfile -STA -ExecutionPolicy Bypass -File "$launcher" "$@"
