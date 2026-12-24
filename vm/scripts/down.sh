#!/usr/bin/env bash
# Gracefully stop both VMs, virtiofsd, and host networking.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

stop_vm chrome
stop_vm pi
stop_virtiofsd
teardown_network
echo "VMs are down"
