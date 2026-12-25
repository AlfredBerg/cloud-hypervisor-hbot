#!/usr/bin/env bash
# Enable/disable a forced proxy + custom CA for Steel Browser in the chrome VM.
# State is persisted on the host under vm/proxy/ so vm:recreate re-applies it.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

PROXY_DIR="$VM_ROOT/proxy"
PROXY_CONFIG="$PROXY_DIR/config"
PROXY_ENABLED="$PROXY_DIR/enabled"
PROXY_CA_DIR="$VM_ROOT/chrome/proxy"
PROXY_CA="$PROXY_CA_DIR/ca.crt"

REMOTE_DIR="/etc/steel-proxy"
REMOTE_PROXY_FILE="$REMOTE_DIR/proxy-url"
REMOTE_CA_FILE="$REMOTE_DIR/ca.crt"
REMOTE_SCRIPT="/usr/local/sbin/steel-proxy.sh"
REMOTE_ENTRYPOINT="/usr/local/bin/steel-proxy-entrypoint.sh"

usage() {
  cat >&2 <<'EOF'
usage:
  task proxy:on PROXY=http://192.168.50.1:8080 [CA=/path/to/proxy-ca.pem]
  task proxy:off
  task proxy:status
EOF
}

chrome_reachable() {
  bash "$VM_ROOT/scripts/ssh.sh" chrome "true" >/dev/null 2>&1
}

upload_remote_scripts() {
  bash "$VM_ROOT/scripts/ssh.sh" chrome \
    "sudo install -d -m 0755 $REMOTE_DIR && sudo tee $REMOTE_SCRIPT >/dev/null && sudo chmod 0755 $REMOTE_SCRIPT" \
    <"$VM_ROOT/chrome/steel-proxy.sh"
  bash "$VM_ROOT/scripts/ssh.sh" chrome \
    "sudo tee $REMOTE_ENTRYPOINT >/dev/null && sudo chmod 0755 $REMOTE_ENTRYPOINT" \
    <"$VM_ROOT/chrome/steel-entrypoint.sh"
}

normalize_url() {
  local url="$1"
  [ -n "$url" ] || die "PROXY is required, e.g. task proxy:on PROXY=http://192.168.50.1:8080"
  case "$url" in
    *$'\n'*|*$'\r'*) die "PROXY_URL must be a single line" ;;
  esac
  if [[ "$url" != *"://"* ]]; then
    url="http://$url"
  fi
  case "$url" in
    http://*|https://*|socks4://*|socks5://*) ;;
    *) die "unsupported proxy URL scheme: $url (use http, https, socks4, or socks5)" ;;
  esac
  printf '%s\n' "$url"
}

find_ca_in_chrome_dir() {
  local candidate
  for candidate in "$PROXY_CA_DIR/ca.pem" "$PROXY_CA_DIR/ca.crt" "$PROXY_CA_DIR/ca.der"; do
    if [ -f "$candidate" ]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  while IFS= read -r candidate; do
    case "$candidate" in
      *.pem|*.crt|*.cer|*.der) printf '%s\n' "$candidate"; return 0 ;;
    esac
  done < <(find "$PROXY_CA_DIR" -maxdepth 1 -type f ! -name '.*' | sort)
  return 1
}

normalize_ca() {
  local src="$1"
  [ -f "$src" ] || die "CA certificate not found: $src"
  mkdir -p "$PROXY_CA_DIR"
  if grep -q -- '-----BEGIN CERTIFICATE-----' "$src"; then
    cp "$src" "$PROXY_CA.tmp"
  else
    command -v openssl >/dev/null 2>&1 \
      || die "CA is not PEM and openssl is unavailable to convert DER: $src"
    openssl x509 -inform DER -in "$src" -out "$PROXY_CA.tmp" >/dev/null 2>&1 \
      || die "failed to parse CA certificate: $src"
  fi
  mv "$PROXY_CA.tmp" "$PROXY_CA"
  chmod 0644 "$PROXY_CA"
}

wait_steel_health() {
  local i
  for i in $(seq 1 30); do
    if curl -fsS -m 5 http://192.168.50.11:3000/v1/health >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  die "Steel did not become healthy at http://192.168.50.11:3000/v1/health"
}

cmd_on() {
  local url="${1:-}" ca="${2:-}"
  mkdir -p "$PROXY_DIR" "$PROXY_CA_DIR"

  if [ -z "$url" ] && [ -f "$PROXY_CONFIG" ]; then
    url="$(head -n 1 "$PROXY_CONFIG" | tr -d '\r\n')"
    echo "reusing saved proxy URL: $url" >&2
  fi
  url="$(normalize_url "$url")"
  printf '%s\n' "$url" >"$PROXY_CONFIG"

  if [ -n "$ca" ]; then
    normalize_ca "$ca"
  elif auto_ca="$(find_ca_in_chrome_dir)"; then
    echo "using CA certificate from $auto_ca" >&2
    normalize_ca "$auto_ca"
  fi
  if [ ! -f "$PROXY_CA" ]; then
    echo "warning: no CA certificate configured; put one in $PROXY_CA_DIR/ or pass CA=/path/to/ca.pem" >&2
  fi
  touch "$PROXY_ENABLED"

  if ! chrome_reachable; then
    echo "proxy config saved on host, but chrome VM is not reachable." >&2
    echo "Run 'task proxy:on' again after 'task vm:up', or 'task vm:recreate VM=chrome'." >&2
    return 0
  fi

  upload_remote_scripts
  printf '%s\n' "$url" | bash "$VM_ROOT/scripts/ssh.sh" chrome \
    "sudo tee $REMOTE_PROXY_FILE >/dev/null"
  if [ -f "$PROXY_CA" ]; then
    bash "$VM_ROOT/scripts/ssh.sh" chrome \
      "sudo tee $REMOTE_CA_FILE >/dev/null && sudo chmod 0644 $REMOTE_CA_FILE" \
      <"$PROXY_CA"
  else
    bash "$VM_ROOT/scripts/ssh.sh" chrome "sudo rm -f $REMOTE_CA_FILE"
  fi
  bash "$VM_ROOT/scripts/ssh.sh" chrome "sudo $REMOTE_SCRIPT apply"
  wait_steel_health
  echo "Steel proxy enabled: $url"
  if [ -f "$PROXY_CA" ]; then
    echo "Steel proxy CA installed: $PROXY_CA"
  fi
}

cmd_off() {
  rm -f "$PROXY_ENABLED"

  if ! chrome_reachable; then
    echo "proxy disabled on host, but chrome VM is not reachable." >&2
    echo "Run 'task proxy:off' again after 'task vm:up', or 'task vm:recreate VM=chrome'." >&2
    return 0
  fi

  upload_remote_scripts
  bash "$VM_ROOT/scripts/ssh.sh" chrome \
    "sudo rm -f $REMOTE_PROXY_FILE $REMOTE_CA_FILE"
  bash "$VM_ROOT/scripts/ssh.sh" chrome "sudo $REMOTE_SCRIPT apply"
  wait_steel_health
  echo "Steel proxy disabled"
}

cmd_status() {
  if [ -f "$PROXY_ENABLED" ] && [ -f "$PROXY_CONFIG" ]; then
    echo "host: enabled ($(head -n 1 "$PROXY_CONFIG" | tr -d '\r\n'))"
  else
    echo "host: disabled"
  fi
  if [ -f "$PROXY_CA" ]; then
    echo "host_ca: $PROXY_CA"
  else
    echo "host_ca: <none>"
  fi

  if chrome_reachable; then
    if bash "$VM_ROOT/scripts/ssh.sh" chrome "test -x $REMOTE_SCRIPT"; then
      bash "$VM_ROOT/scripts/ssh.sh" chrome "sudo $REMOTE_SCRIPT status"
    else
      echo "chrome_vm: steel-proxy script not installed yet"
    fi
  else
    echo "chrome_vm: unreachable"
  fi
}

case "${1:-}" in
  on) shift; cmd_on "$@" ;;
  off) cmd_off ;;
  status) cmd_status ;;
  *) usage; exit 2 ;;
esac
