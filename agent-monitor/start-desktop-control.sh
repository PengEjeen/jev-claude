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

# Paths are taken apart with parameter expansion, and the trailing "x" keeps command substitution from
# dropping trailing newlines of the directory name. CDPATH is cleared because it makes cd print the path.
source_path=${BASH_SOURCE[0]}
if [[ $source_path == */* ]]; then source_dir=${source_path%/*}; else source_dir=.; fi
script_dir=$(CDPATH='' cd -- "${source_dir:-/}" && pwd && printf x)
script_dir=${script_dir%$'\nx'}
launcher=$(wslpath -w "$script_dir/start-desktop-control.ps1")

# Tell the Windows side which distribution and repository it was started from. These are defaults only:
# -Distribution / -Repo given on the command line still win. WSLENV forwards them to Windows unchanged
# (no /u flag: some WSL builds then drop the variable instead of forwarding it).
export JEV_WSL_REPO=${script_dir%/*}
JEV_WSL_REPO=${JEV_WSL_REPO:-/}
wslenv=JEV_WSL_REPO
JEV_WSL_DISTRO=${JEV_WSL_DISTRO:-${WSL_DISTRO_NAME:-}}
if [[ -n $JEV_WSL_DISTRO ]]; then
    export JEV_WSL_DISTRO
    wslenv+=:JEV_WSL_DISTRO
fi
# Lets the launcher ask before it closes an open ChatGPT: Windows sees some WSL terminals as a plain pipe.
export JEV_WSL_TTY=0
if [[ -t 0 && -t 1 ]]; then JEV_WSL_TTY=1; fi
wslenv+=:JEV_WSL_TTY
export WSLENV=${WSLENV:+$WSLENV:}$wslenv
exec "$powershell" -NoProfile -STA -ExecutionPolicy Bypass -File "$launcher" "$@"
