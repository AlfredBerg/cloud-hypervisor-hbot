#!/usr/bin/env bash
# SSH into pi or chrome VM as ubuntu, forwarding any extra command arguments.
# Usage: ssh.sh pi|chrome [command...]
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

vm="${1:-}"
[ -n "$vm" ] || die "usage: ssh.sh pi|chrome [command...]"
shift
ip="$(vm_ip "$vm")"
[ -f "$SSH_KEY" ] || die "SSH key not found: $SSH_KEY (set SSH_KEY)"

ssh_opts=(
  -i "$SSH_KEY"
  -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=no
  -o UserKnownHostsFile=/dev/null
  -o LogLevel=ERROR
  -o ConnectTimeout=10
)
# SSH only allocates a remote pty automatically for interactive login shells.
# Commands like `pi` run as a remote command, so ask for a tty explicitly.
if [ "${SSH_TTY:-0}" = "1" ]; then
  ssh_opts+=(-t)
fi
if [ "$#" -gt 0 ]; then
  exec ssh "${ssh_opts[@]}" "ubuntu@$ip" "$@"
else
  exec ssh "${ssh_opts[@]}" "ubuntu@$ip"
fi
