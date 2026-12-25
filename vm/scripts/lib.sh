#!/usr/bin/env bash
# Shared host-side helpers for the two-VM Cloud Hypervisor setup.
set -euo pipefail

# Host admin tools such as nft/ip often live in sbin, which is not always on a
# non-root user's PATH even though sudo can find them.
export PATH="$PATH:/usr/sbin:/sbin"

VM_ROOT="${VM_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ASSET_ROOT="${ASSET_ROOT:-$(cd "$VM_ROOT/.." && pwd)}"

CH_BIN="${CH_BIN:-$ASSET_ROOT/cloud-hypervisor}"
CH_REMOTE="${CH_REMOTE:-$ASSET_ROOT/ch-remote}"
FIRMWARE="${FIRMWARE:-$ASSET_ROOT/CLOUDHV.fd}"
BASE_IMAGE="${BASE_IMAGE:-$VM_ROOT/base/ubuntu-24.04-cloudimg.raw}"
PI_CONFIG_HOST_DIR="${PI_CONFIG_HOST_DIR:-$VM_ROOT/pi-config}"
PI_DOCS_HOST_DIR="${PI_DOCS_HOST_DIR:-$VM_ROOT/pi/docs}"
WEB_HBOT_DIR="${WEB_HBOT_DIR:-$ASSET_ROOT/git/web-hbot}"
DEBUG_KEY="${DEBUG_KEY:-$VM_ROOT/keys/debug_key}"
SSH_KEY="${SSH_KEY:-$DEBUG_KEY}"

if [ "$(id -u)" -eq 0 ]; then
  SUDO="${SUDO:-}"
else
  SUDO="${SUDO:-sudo}"
fi

BRIDGE="ch-br0"
BRIDGE_IP="192.168.50.1"
VM_SUBNET="192.168.50.0/24"
OUT_IFACE="${OUT_IFACE:-}"

IPT_FORWARD_CHAIN="CH_VM_FORWARD"

VIRTIOFSD_PID="$VM_ROOT/run/virtiofsd-pi.pid"
VIRTIOFSD_SOCK="$VM_ROOT/run/virtiofsd-pi.sock"
# virtiofsd writes its own locked pid file next to --socket-path.
VIRTIOFSD_PIDFILE="$VIRTIOFSD_SOCK.pid"
VIRTIOFSD_LOG="$VM_ROOT/run/virtiofsd-pi.log"

# Second virtio-fs share: the LLM wiki/docs directory (mounted at /home/ubuntu/docs).
VIRTIOFSD_DOCS_PID="$VM_ROOT/run/virtiofsd-docs.pid"
VIRTIOFSD_DOCS_SOCK="$VM_ROOT/run/virtiofsd-docs.sock"
VIRTIOFSD_DOCS_PIDFILE="$VIRTIOFSD_DOCS_SOCK.pid"
VIRTIOFSD_DOCS_LOG="$VM_ROOT/run/virtiofsd-docs.log"

die() {
  echo "error: $*" >&2
  exit 1
}

run_sudo() {
  if [ -n "$SUDO" ]; then
    "$SUDO" "$@"
  else
    "$@"
  fi
}

vm_ip() {
  case "$1" in
    pi) echo "192.168.50.10" ;;
    chrome) echo "192.168.50.11" ;;
    *) die "unknown VM: $1" ;;
  esac
}

vm_mac() {
  case "$1" in
    pi) echo "12:34:56:78:90:10" ;;
    chrome) echo "12:34:56:78:90:11" ;;
    *) die "unknown VM: $1" ;;
  esac
}

vm_tap() {
  case "$1" in
    pi) echo "ch-tap0" ;;
    chrome) echo "ch-tap1" ;;
    *) die "unknown VM: $1" ;;
  esac
}

vm_cpus() {
  case "$1" in
    pi) echo "2" ;;
    chrome) echo "3" ;;
    *) die "unknown VM: $1" ;;
  esac
}

vm_mem_mb() {
  case "$1" in
    pi) echo "2048" ;;
    chrome) echo "4096" ;;
    *) die "unknown VM: $1" ;;
  esac
}

vm_disk_gb() {
  case "$1" in
    pi) echo "10" ;;
    chrome) echo "12" ;;
    *) die "unknown VM: $1" ;;
  esac
}

pid_alive_file() {
  [ -f "$1" ] || return 1
  local pid
  pid="$(cat "$1" 2>/dev/null || true)"
  [ -n "$pid" ] && [ -d "/proc/$pid" ]
}

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "missing required host command: $1"
}

find_virtiofsd() {
  if [ -n "${VIRTIOFSD_BIN:-}" ]; then
    echo "$VIRTIOFSD_BIN"
    return 0
  fi
  local candidate
  for candidate in \
    "$(command -v virtiofsd 2>/dev/null || true)" \
    /usr/libexec/virtiofsd \
    /usr/lib/qemu/virtiofsd \
    /usr/bin/virtiofsd; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

detect_out_iface() {
  if [ -n "$OUT_IFACE" ]; then
    echo "$OUT_IFACE"
    return 0
  fi
  # Pick the physical uplink default route, skipping tailscale0 so that an
  # active Tailscale exit node does not get baked into the rendered rules.
  ip route show default | awk '
    /default/ {
      for (i = 1; i <= NF; i++) {
        if ($i == "dev" && $(i + 1) != "tailscale0") {
          print $(i + 1)
          exit
        }
      }
    }'
}

list_docker_ifaces() {
  # Always include docker0; add any Docker user-defined bridges (br-*).
  echo docker0
  local iface
  while IFS= read -r iface; do
    [ -n "$iface" ] || continue
    [ "$iface" = "$BRIDGE" ] && continue
    case "$iface" in
      br-*) echo "$iface" ;;
    esac
  done < <(ip -o link show 2>/dev/null | awk -F': ' '{print $2}' | sed 's/@.*//' || true)
}

detect_docker_ifaces() {
  local out="" n
  while IFS= read -r n; do
    [ -n "$n" ] || continue
    if [ -z "$out" ]; then
      out="\"$n\""
    else
      out="$out, \"$n\""
    fi
  done < <(list_docker_ifaces)
  echo "$out"
}

ensure_base() {
  if [ -f "$BASE_IMAGE" ]; then
    return 0
  fi
  local img="$VM_ROOT/base/noble-server-cloudimg-amd64.img"
  if [ -f "$img" ]; then
    need_cmd qemu-img
    echo "converting $img -> $BASE_IMAGE"
    qemu-img convert -p -f qcow2 -O raw "$img" "$BASE_IMAGE"
    return 0
  fi
  die "missing base image $BASE_IMAGE (download noble-server-cloudimg-amd64.img to $VM_ROOT/base/ and convert it to raw)"
}

render_cloud_init() {
  local vm="$1"
  bash "$VM_ROOT/scripts/render_cloud_init.sh" "$vm"
}

build_seed() {
  local vm="$1"
  local dir="$VM_ROOT/$vm"
  need_cmd cloud-localds
  render_cloud_init "$vm"
  rm -f "$dir/seed.img"
  cloud-localds -N "$dir/network-config" "$dir/seed.img" "$dir/user-data" "$dir/meta-data"
}

ensure_seed() {
  local vm="$1"
  local dir="$VM_ROOT/$vm"
  if [ ! -f "$dir/seed.img" ]; then
    build_seed "$vm"
  fi
}

ensure_disk() {
  local vm="$1"
  local dir="$VM_ROOT/$vm"
  local disk="$dir/disk.raw"
  ensure_seed "$vm"
  if [ -f "$disk" ]; then
    return 0
  fi
  ensure_base
  need_cmd qemu-img
  echo "creating $vm disk from $BASE_IMAGE"
  cp --reflink=auto "$BASE_IMAGE" "$disk"
  qemu-img resize -f raw "$disk" "$(vm_disk_gb "$vm")G" >/dev/null
}

render_nft() {
  local docker_ifaces
  docker_ifaces="$(detect_docker_ifaces)"
  sed \
    -e "s|@OUT_IFACE@|$OUT_IFACE|g" \
    -e "s|@DOCKER_IFACES@|$docker_ifaces|g" \
    "$VM_ROOT/nftables.nft" >"$VM_ROOT/run/nftables.nft"
}

setup_iptables_forward() {
  # Host Docker/UFW install an iptables FORWARD chain with policy DROP. A
  # separate nftables base chain cannot override another base chain's DROP, so
  # add a dedicated chain jumped to before the existing FORWARD rules.
  need_cmd iptables
  local chain="$IPT_FORWARD_CHAIN"
  local iface

  while run_sudo iptables -C FORWARD -j "$chain" 2>/dev/null; do
    run_sudo iptables -D FORWARD -j "$chain"
  done
  run_sudo iptables -N "$chain" 2>/dev/null || run_sudo iptables -F "$chain"
  run_sudo iptables -A "$chain" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
  # VM outbound to the uplink. Inbound initiated from the uplink is only
  # allowed as RELATED/ESTABLISHED replies, so LAN hosts cannot reach VM ports.
  run_sudo iptables -A "$chain" -i "$BRIDGE" -o "$OUT_IFACE" -j ACCEPT
  while IFS= read -r iface; do
    [ -n "$iface" ] || continue
    run_sudo iptables -A "$chain" -i "$BRIDGE" -o "$iface" -j ACCEPT
    run_sudo iptables -A "$chain" -i "$iface" -o "$BRIDGE" -j ACCEPT
  done < <(list_docker_ifaces)
  run_sudo iptables -A "$chain" -i tailscale0 -o "$BRIDGE" -j ACCEPT
  run_sudo iptables -A "$chain" -i "$BRIDGE" -o tailscale0 -j ACCEPT
  run_sudo iptables -I FORWARD 1 -j "$chain"
}

remove_iptables_forward() {
  command -v iptables >/dev/null 2>&1 || return 0
  local chain="$IPT_FORWARD_CHAIN"
  while run_sudo iptables -C FORWARD -j "$chain" 2>/dev/null; do
    run_sudo iptables -D FORWARD -j "$chain" || break
  done
  run_sudo iptables -F "$chain" 2>/dev/null || true
  run_sudo iptables -X "$chain" 2>/dev/null || true
}

setup_network() {
  need_cmd ip
  need_cmd nft
  need_cmd iptables
  OUT_IFACE="$(detect_out_iface)"
  [ -n "$OUT_IFACE" ] || die "could not detect default-route interface; set OUT_IFACE"

  if ! ip link show "$BRIDGE" >/dev/null 2>&1; then
    run_sudo ip link add "$BRIDGE" type bridge
  fi
  run_sudo ip addr replace "$BRIDGE_IP/24" dev "$BRIDGE"
  run_sudo ip link set "$BRIDGE" up

  local vm tap
  for vm in pi chrome; do
    tap="$(vm_tap "$vm")"
    if ! ip link show "$tap" >/dev/null 2>&1; then
      run_sudo ip tuntap add dev "$tap" mode tap user "$(id -un)"
    fi
    # Taps can be persistent across runs and may carry stale addresses from
    # older single-VM setups, which would create competing connected routes.
    run_sudo ip addr flush dev "$tap"
    run_sudo ip link set "$tap" master "$BRIDGE"
    run_sudo ip link set "$tap" up
  done

  run_sudo sysctl -q -w net.ipv4.ip_forward=1 >/dev/null

  render_nft
  run_sudo nft delete table ip ch_vm 2>/dev/null || true
  run_sudo nft -f "$VM_ROOT/run/nftables.nft"
  setup_iptables_forward
}

teardown_network() {
  remove_iptables_forward
  run_sudo nft delete table ip ch_vm 2>/dev/null || true
  local vm tap
  for vm in chrome pi; do
    tap="$(vm_tap "$vm")"
    if ip link show "$tap" >/dev/null 2>&1; then
      run_sudo ip link del "$tap" || true
    fi
  done
  if ip link show "$BRIDGE" >/dev/null 2>&1; then
    run_sudo ip link del "$BRIDGE" || true
  fi
}

start_virtiofsd_instance() {
  local label="$1" shared_dir="$2" pidfile="$3" sock="$4" lock_pidfile="$5" log="$6"
  local vfsd
  vfsd="$(find_virtiofsd)" || die "missing virtiofsd binary (set VIRTIOFSD_BIN)"
  [ -d "$shared_dir" ] || die "$label host dir does not exist: $shared_dir"

  if pid_alive_file "$pidfile" && [ -S "$sock" ]; then
    return 0
  fi
  mkdir -p "$VM_ROOT/run"

  # Clean up any leftover virtiofsd holding the locked .sock.pid file. This can
  # happen if an earlier run died or was interrupted, and would otherwise make
  # the new virtiofsd fail with EAGAIN creating its pid file.
  kill_pidfile "$pidfile"
  kill_pidfile "$lock_pidfile"
  rm -f "$pidfile" "$sock"
  run_sudo rm -f "$lock_pidfile"
  echo "starting virtiofsd ($label) sharing $shared_dir"
  run_sudo sh -c "nohup '$vfsd' --socket-path='$sock' --shared-dir='$shared_dir' --cache=auto --sandbox=none >>'$log' 2>&1 & echo \$! >'$pidfile'"

  local i
  for i in $(seq 1 50); do
    [ -S "$sock" ] && break
    sleep 0.1
  done
  if [ ! -S "$sock" ]; then
    echo "virtiofsd ($label) did not create $sock; recent log:" >&2
    tail -n 50 "$log" >&2 || true
    die "virtiofsd ($label) failed to start"
  fi
  run_sudo chmod 0666 "$sock" 2>/dev/null || true
}

start_virtiofsd() {
  [ -d "$PI_CONFIG_HOST_DIR" ] || die "pi config host dir does not exist: $PI_CONFIG_HOST_DIR (set PI_CONFIG_HOST_DIR)"

  # Make the compiled bctl and web-hbot skills available inside VM1 via the
  # shared config dir (pi scans ~/.pi/agent/bin via PATH and ~/.pi/agent/skills).
  if [ -x "$VM_ROOT/bin/bctl" ] && mkdir -p "$PI_CONFIG_HOST_DIR/bin" 2>/dev/null; then
    install -m 0755 "$VM_ROOT/bin/bctl" "$PI_CONFIG_HOST_DIR/bin/bctl" 2>/dev/null || true
  fi
  if mkdir -p "$PI_CONFIG_HOST_DIR/skills" 2>/dev/null; then
    if [ -d "$WEB_HBOT_DIR/.agents/skills" ]; then
      cp -a "$WEB_HBOT_DIR/.agents/skills/." "$PI_CONFIG_HOST_DIR/skills/" 2>/dev/null || true
    fi
    if [ -d "$WEB_HBOT_DIR/tools/chrome-agent/skills/bctl" ]; then
      mkdir -p "$PI_CONFIG_HOST_DIR/skills/bctl" 2>/dev/null || true
      cp -a "$WEB_HBOT_DIR/tools/chrome-agent/skills/bctl/." "$PI_CONFIG_HOST_DIR/skills/bctl/" 2>/dev/null || true
    fi
  fi

  mkdir -p "$PI_DOCS_HOST_DIR" 2>/dev/null || true
  start_virtiofsd_instance "pi-config" "$PI_CONFIG_HOST_DIR" \
    "$VIRTIOFSD_PID" "$VIRTIOFSD_SOCK" "$VIRTIOFSD_PIDFILE" "$VIRTIOFSD_LOG"
  start_virtiofsd_instance "pi-docs" "$PI_DOCS_HOST_DIR" \
    "$VIRTIOFSD_DOCS_PID" "$VIRTIOFSD_DOCS_SOCK" "$VIRTIOFSD_DOCS_PIDFILE" "$VIRTIOFSD_DOCS_LOG"
}

kill_pidfile() {
  local f="$1" pid i
  [ -f "$f" ] || return 0
  pid="$(run_sudo cat "$f" 2>/dev/null || true)"
  [ -n "$pid" ] || return 0
  if [ -d "/proc/$pid" ]; then
    run_sudo kill "$pid" 2>/dev/null || true
    for i in $(seq 1 50); do
      [ -d "/proc/$pid" ] || break
      sleep 0.1
    done
    if [ -d "/proc/$pid" ]; then
      run_sudo kill -9 "$pid" 2>/dev/null || true
      sleep 0.2
    fi
  fi
}

stop_virtiofsd() {
  kill_pidfile "$VIRTIOFSD_PID"
  kill_pidfile "$VIRTIOFSD_PIDFILE"
  run_sudo rm -f "$VIRTIOFSD_PID" "$VIRTIOFSD_SOCK" "$VIRTIOFSD_PIDFILE"
  kill_pidfile "$VIRTIOFSD_DOCS_PID"
  kill_pidfile "$VIRTIOFSD_DOCS_PIDFILE"
  run_sudo rm -f "$VIRTIOFSD_DOCS_PID" "$VIRTIOFSD_DOCS_SOCK" "$VIRTIOFSD_DOCS_PIDFILE"
}

check_host_launch_prereqs() {
  [ -x "$CH_BIN" ] || die "missing executable Cloud Hypervisor binary: $CH_BIN"
  [ -f "$FIRMWARE" ] || die "missing firmware: $FIRMWARE (download EDK2 CLOUDHV.fd from https://github.com/cloud-hypervisor/edk2/releases)"
  [ -e /dev/kvm ] || die "/dev/kvm is not available on this host"
}

start_vm() {
  local vm="$1"
  local dir="$VM_ROOT/$vm"
  local pidfile="$VM_ROOT/run/$vm.pid"
  local api="$VM_ROOT/run/$vm.api.sock"
  local tap mac cpus mem disk seed serial chlog mem_spec
  tap="$(vm_tap "$vm")"
  mac="$(vm_mac "$vm")"
  cpus="$(vm_cpus "$vm")"
  mem="$(vm_mem_mb "$vm")"
  disk="$dir/disk.raw"
  seed="$dir/seed.img"
  serial="$dir/serial.log"
  chlog="$dir/cloud-hypervisor.log"

  if pid_alive_file "$pidfile"; then
    echo "$vm already running (pid $(cat "$pidfile"))"
    return 0
  fi

  check_host_launch_prereqs
  ensure_disk "$vm"
  rm -f "$pidfile" "$api"
  mkdir -p "$VM_ROOT/run"

  if [ "$vm" = "pi" ]; then
    mem_spec="size=${mem}M,shared=on"
  else
    mem_spec="size=${mem}M"
  fi
  local -a args=(
    --firmware "$FIRMWARE"
    --api-socket "path=$api"
    --disk "path=$disk,image_type=raw" "path=$seed,image_type=raw"
    --net "tap=$tap,mac=$mac"
    --cpus "boot=$cpus"
    --memory "$mem_spec"
    --serial "file=$serial"
    --console off
  )
  if [ "$vm" = "pi" ]; then
    [ -S "$VIRTIOFSD_SOCK" ] || die "virtiofsd socket $VIRTIOFSD_SOCK is missing; start virtiofsd first"
    [ -S "$VIRTIOFSD_DOCS_SOCK" ] || die "virtiofsd socket $VIRTIOFSD_DOCS_SOCK is missing; start virtiofsd first"
    args+=(--fs "tag=pi-config,socket=$VIRTIOFSD_SOCK" "tag=pi-docs,socket=$VIRTIOFSD_DOCS_SOCK")
  fi

  echo "starting $vm VM ($cpus vCPU, ${mem} MB RAM)"
  nohup setsid "$CH_BIN" "${args[@]}" </dev/null >>"$chlog" 2>&1 &
  local chpid=$!
  echo "$chpid" >"$pidfile"

  sleep 1
  if ! pid_alive_file "$pidfile"; then
    rm -f "$pidfile" "$api"
    echo "cloud-hypervisor exited for $vm; log:" >&2
    tail -n 50 "$chlog" >&2 || true
    die "failed to start $vm VM"
  fi
}

stop_vm() {
  local vm="$1"
  local pidfile="$VM_ROOT/run/$vm.pid"
  local api="$VM_ROOT/run/$vm.api.sock"
  if ! pid_alive_file "$pidfile"; then
    rm -f "$pidfile" "$api"
    return 0
  fi
  local pid
  pid="$(cat "$pidfile")"
  echo "stopping $vm VM (pid $pid)"
  if [ -S "$api" ] && [ -x "$CH_REMOTE" ]; then
    "$CH_REMOTE" --api-socket "$api" shutdown >/dev/null 2>&1 || true
  fi
  local i
  for i in $(seq 1 200); do
    [ -d "/proc/$pid" ] || break
    sleep 0.1
  done
  if [ -d "/proc/$pid" ]; then
    kill "$pid" 2>/dev/null || true
    for i in $(seq 1 50); do
      [ -d "/proc/$pid" ] || break
      sleep 0.1
    done
  fi
  if [ -d "/proc/$pid" ]; then
    kill -9 "$pid" 2>/dev/null || true
    sleep 0.2
  fi
  rm -f "$pidfile" "$api"
}
