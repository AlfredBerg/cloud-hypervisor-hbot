#!/usr/bin/env bash
# Show VM, virtiofsd, and network state.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

for vm in pi chrome; do
  pidfile="$VM_ROOT/run/$vm.pid"
  if pid_alive_file "$pidfile"; then
    echo "$vm: running (pid $(cat "$pidfile")) ip=$(vm_ip "$vm") tap=$(vm_tap "$vm")"
  else
    echo "$vm: stopped ip=$(vm_ip "$vm") tap=$(vm_tap "$vm")"
  fi
done

for entry in \
  "pi-config|$PI_CONFIG_HOST_DIR|$VIRTIOFSD_PID|$VIRTIOFSD_SOCK" \
  "pi-docs|$PI_DOCS_HOST_DIR|$VIRTIOFSD_DOCS_PID|$VIRTIOFSD_DOCS_SOCK"; do
  IFS='|' read -r name shared pidfile sock <<<"$entry"
  if pid_alive_file "$pidfile"; then
    echo "virtiofsd ($name): running (pid $(cat "$pidfile")) shared=$shared"
  else
    echo "virtiofsd ($name): stopped shared=$shared"
  fi
  if [ -S "$sock" ]; then
    echo "virtiofsd ($name) socket: $sock"
  fi
done

if ip link show "$BRIDGE" >/dev/null 2>&1; then
  ip -br addr show "$BRIDGE"
else
  echo "network: $BRIDGE not present"
fi
ip -br link show 2>/dev/null | awk '$1 ~ /^ch-tap/ {print "tap:", $0}' || true
if run_sudo nft list table ip ch_vm >/dev/null 2>&1; then
  echo "nftables: table ip ch_vm present"
else
  echo "nftables: table ip ch_vm absent"
fi
if command -v iptables >/dev/null 2>&1; then
  if run_sudo iptables -C FORWARD -j "$IPT_FORWARD_CHAIN" >/dev/null 2>&1; then
    echo "iptables: FORWARD -> $IPT_FORWARD_CHAIN present"
  else
    echo "iptables: FORWARD -> $IPT_FORWARD_CHAIN absent"
  fi
fi
