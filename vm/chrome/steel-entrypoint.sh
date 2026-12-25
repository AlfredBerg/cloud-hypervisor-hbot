#!/bin/sh
# Container entrypoint wrapper: install the optional Steel proxy CA certificate
# into the system, Node, and Chromium/NSS trust stores, then exec Steel's own
# entrypoint. Installed by cloud-init and bind-mounted into the container.
set -eu

if [ -n "${STEEL_PROXY_CA:-}" ] && [ -f "$STEEL_PROXY_CA" ]; then
  install -D -m 0644 "$STEEL_PROXY_CA" /usr/local/share/ca-certificates/steel-proxy-ca.crt
  update-ca-certificates >/dev/null 2>&1 || true

  export NODE_EXTRA_CA_CERTS=/usr/local/share/ca-certificates/steel-proxy-ca.crt

  if command -v certutil >/dev/null 2>&1; then
    mkdir -p /root/.pki/nssdb
    if [ ! -f /root/.pki/nssdb/cert9.db ]; then
      certutil -d sql:/root/.pki/nssdb -N --empty-password >/dev/null 2>&1 || true
    fi
    certutil -d sql:/root/.pki/nssdb -D -n "Steel Proxy CA" >/dev/null 2>&1 || true
    certutil -d sql:/root/.pki/nssdb -A -a -n "Steel Proxy CA" -t "C,," \
      -i "$STEEL_PROXY_CA"
  fi
fi

exec /app/api/entrypoint.sh "$@"
