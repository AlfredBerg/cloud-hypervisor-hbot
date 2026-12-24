#!/usr/bin/env bash
# Idempotently bring up host networking, virtiofsd, and both VMs.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

need_cmd ip
need_cmd nft
need_cmd qemu-img
need_cmd cloud-localds

setup_network
start_virtiofsd
start_vm pi
start_vm chrome
echo "VMs are up: pi=$(vm_ip pi), chrome=$(vm_ip chrome)"
