#!/usr/bin/env bash
# Ensure a Steel Browser session exists, attach bctl in the pi VM, then start
# an interactive pi session over SSH. Extra arguments are passed to pi.
# Usage: chat.sh [pi args...]
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

need_cmd curl

steel_base="http://192.168.50.11:3000"
curl -fsS -m 5 "$steel_base/v1/health" >/dev/null \
  || die "Steel is not healthy at $steel_base (is the chrome VM up?)"

sessions="$(curl -fsS -m 5 "$steel_base/v1/sessions")" \
  || die "failed to query Steel sessions at $steel_base"
if ! printf '%s' "$sessions" | grep -qE '"status"[[:space:]]*:[[:space:]]*"live"'; then
  curl -fsS -m 10 -X POST "$steel_base/v1/sessions" \
    -H 'Content-Type: application/json' -d '{}' >/dev/null \
    || die "failed to create Steel session at $steel_base"
fi

# Re-attach on every start so a relaunched Steel/Chrome session gets a fresh
# CDP websocket. In remote mode `bctl stop` only stops the local daemon.
bash "$VM_ROOT/scripts/ssh.sh" pi \
  'bctl --session steel stop >/dev/null 2>&1 || true; bctl --session steel attach --cdp 192.168.50.11:9223 >/dev/null'

echo "Steel session live, bctl attached; starting pi..." >&2

export SSH_TTY=1
if [ "$#" -gt 0 ]; then
  exec bash "$VM_ROOT/scripts/ssh.sh" pi pi "$@"
else
  exec bash "$VM_ROOT/scripts/ssh.sh" pi pi
fi
