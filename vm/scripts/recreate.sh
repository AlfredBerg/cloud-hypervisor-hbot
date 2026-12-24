#!/usr/bin/env bash
# Rebuild selected VM raw disks + cloud-init seeds and start them.
# Usage: recreate.sh [all|pi|chrome]
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

target="${1:-all}"
case "$target" in
  all) vms=(pi chrome) ;;
  pi) vms=(pi) ;;
  chrome) vms=(chrome) ;;
  *) die "usage: recreate.sh [all|pi|chrome]" ;;
esac

for vm in "${vms[@]}"; do
  stop_vm "$vm"
  dir="$VM_ROOT/$vm"
  echo "removing old files for $vm"
  rm -f "$dir/disk.raw" "$dir/seed.img" "$dir/serial.log"
done

need_cmd ip
need_cmd nft
need_cmd qemu-img
need_cmd cloud-localds

setup_network
start_virtiofsd
for vm in "${vms[@]}"; do
  start_vm "$vm"
done
echo "recreated: ${vms[*]}"
