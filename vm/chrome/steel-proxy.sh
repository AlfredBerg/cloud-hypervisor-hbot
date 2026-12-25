#!/usr/bin/env bash
# Runs in the chrome VM as root. Applies optional proxy/CA config and
# (re)starts the pinned Steel Browser container.
set -euo pipefail

STEEL_IMAGE="ghcr.io/steel-dev/steel-browser@sha256:024ff01ae9f92cd953a8d287ce5dee4bbd9bf5e3453f7e472bb581362cee713d"
CONFIG_DIR="${STEEL_PROXY_CONFIG_DIR:-/etc/steel-proxy}"
PROXY_FILE="$CONFIG_DIR/proxy-url"
CA_FILE="$CONFIG_DIR/ca.crt"
PATCH_DIR=/opt/steel-patches
PATCH_VERSION=1
ENTRYPOINT_SRC=/usr/local/bin/steel-proxy-entrypoint.sh
CONTAINER=steel-browser

ensure_image() {
  if ! docker image inspect "$STEEL_IMAGE" >/dev/null 2>&1; then
    echo "Steel image not present locally in the chrome VM; pulling pinned image..." >&2
    docker pull "$STEEL_IMAGE"
  fi
}

ensure_patches() {
  mkdir -p "$PATCH_DIR"
  if [ "$(cat "$PATCH_DIR/.version" 2>/dev/null || true)" = "$PATCH_VERSION" ] &&
    [ -s "$PATCH_DIR/casting.handler.js" ] &&
    [ -s "$PATCH_DIR/index.js" ] &&
    [ -s "$PATCH_DIR/session.service.js" ]; then
    return 0
  fi

  ensure_image
  local tmp cid
  tmp="$(mktemp -d)"
  cid="$(docker create "$STEEL_IMAGE")"
  docker cp "$cid:/app/api/build/plugins/browser-socket/casting.handler.js" \
    "$tmp/casting.handler.js" >/dev/null
  docker cp "$cid:/app/api/build/index.js" "$tmp/index.js" >/dev/null
  docker cp "$cid:/app/api/build/services/session.service.js" \
    "$tmp/session.service.js" >/dev/null
  docker rm "$cid" >/dev/null

  python3 - "$tmp" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])

# Work around the Steel 0.5.6 live-view bug: the session player connects to
# /v1/sessions/cast, but casting.handler.js expects /v1/sessions/<id>/cast and
# rejects the request ("Cast Session cast?tabInfo=true not found"). Since Steel
# has one active session, accept the /v1/sessions/cast route for that session.
p = root / "casting.handler.js"
s = p.read_text()
old = """    const id = request.url?.split("/sessions/")[1].split("/cast")[0];
    if (!id) {
        console.error("Cast Session ID not found");
        socket.destroy();
        return;
    }
    const session = await sessionService.activeSession;
    if (!session || session.id !== id) {
        console.error(`Cast Session ${id} not found`);
        socket.destroy();
        return;
    }
"""
new = """    const session = await sessionService.activeSession;
    if (!session) {
        console.error("Cast Session not found");
        socket.destroy();
        return;
    }
"""
if old in s:
    s = s.replace(old, new, 1)
elif "Cast Session not found" not in s:
    raise SystemExit("unexpected casting.handler.js; refusing to start unpatched Steel")
p.write_text(s)

# Steel 0.5.6 parses PROXY_URL but does not pass it to the plugin, so the idle
# browser ignores it. Wire it up as the default proxy.
p = root / "index.js"
s = p.read_text()
old = """    await server.register(steelBrowserPlugin, {
        fileStorage: {
            maxSizePerSession: 100 * MB,
        },
        recording: {
            maxBytes: 64 * MB,
        },
    });
"""
new = """    await server.register(steelBrowserPlugin, {
        fileStorage: {
            maxSizePerSession: 100 * MB,
        },
        recording: {
            maxBytes: 64 * MB,
        },
        defaultProxyUrl: process.env.PROXY_URL || undefined,
    });
"""
if old in s:
    s = s.replace(old, new, 1)
elif "defaultProxyUrl: process.env.PROXY_URL" not in s:
    raise SystemExit("unexpected index.js; refusing to start unpatched Steel")
p.write_text(s)

# Sessions without an explicit proxy should inherit PROXY_URL too, so Chrome and
# Steel's own timezone lookup use the proxy-chain (authentication, accounting).
p = root / "session.service.js"
s = p.read_text()
if "const effectiveProxyUrl = proxyUrl || env.PROXY_URL" not in s:
    replacements = [
        (
            "caCertificates, } = options;\n        // start fetching timezone as early as possible",
            "caCertificates, } = options;\n        const effectiveProxyUrl = proxyUrl || env.PROXY_URL;\n        // start fetching timezone as early as possible",
        ),
        (
            "            : this.timezoneFetcher.resolveTimezone(proxyUrl, env.DEFAULT_TIMEZONE",
            "            : this.timezoneFetcher.resolveTimezone(effectiveProxyUrl, env.DEFAULT_TIMEZONE",
        ),
        (
            "            proxy: proxyUrl,\n            solveCaptcha: false,",
            "            proxy: effectiveProxyUrl,\n            solveCaptcha: false,",
        ),
        (
            "        if (proxyUrl) {\n            session.proxyServer = await this.proxyFactory(proxyUrl, normalizedOptimize);",
            "        if (effectiveProxyUrl) {\n            session.proxyServer = await this.proxyFactory(effectiveProxyUrl, normalizedOptimize);",
        ),
    ]
    for old, new in replacements:
        if old not in s:
            raise SystemExit(
                f"unexpected session.service.js; missing patch target: {old[:60]!r}"
            )
        s = s.replace(old, new, 1)
p.write_text(s)
PY

  install -m 0644 "$tmp/casting.handler.js" "$PATCH_DIR/casting.handler.js"
  install -m 0644 "$tmp/index.js" "$PATCH_DIR/index.js"
  install -m 0644 "$tmp/session.service.js" "$PATCH_DIR/session.service.js"
  printf '%s\n' "$PATCH_VERSION" >"$PATCH_DIR/.version"
  rm -rf "$tmp"
}

ca_spki_hash() {
  openssl x509 -in "$CA_FILE" -pubkey -noout \
    | openssl pkey -pubin -outform der \
    | openssl dgst -sha256 -binary \
    | openssl enc -base64 \
    | tr -d '\r\n'
}

wait_health() {
  echo "waiting for Steel health endpoint..."
  local i=0
  while [ "$i" -lt 30 ]; do
    if curl -fsS http://192.168.50.11:3000/v1/health >/dev/null 2>&1; then
      echo "Steel is healthy"
      return 0
    fi
    i=$((i + 1))
    sleep 2
  done
  echo "warning: Steel health check did not pass yet" >&2
  docker ps --filter "name=$CONTAINER" >&2 || true
  return 0
}

apply() {
  command -v docker >/dev/null 2>&1 || {
    echo "docker is not installed in this VM" >&2
    exit 1
  }
  [ -f "$ENTRYPOINT_SRC" ] || {
    echo "missing $ENTRYPOINT_SRC" >&2
    exit 1
  }

  ensure_image
  docker volume create steel-logs >/dev/null
  docker volume create steel-exports >/dev/null
  ensure_patches

  local proxy_url=""
  if [ -s "$PROXY_FILE" ]; then
    proxy_url="$(head -n 1 "$PROXY_FILE" | tr -d '\r\n')"
  fi

  local -a args=(
    -d
    --name "$CONTAINER"
    --restart unless-stopped
    --shm-size=1g
    -p 0.0.0.0:3000:3000
    -p 0.0.0.0:9223:9223
    -e DOMAIN=192.168.50.11:3000
    -e CDP_DOMAIN=192.168.50.11:9223
    -e CHROME_HEADLESS=true
    -e LOG_STORAGE_ENABLED=true
    -e LOG_STORAGE_PATH=/data/logs/browser-logs.duckdb
    -v steel-logs:/data/logs
    -v steel-exports:/tmp/steel-browser-exports
    -v "$PATCH_DIR/casting.handler.js:/app/api/build/plugins/browser-socket/casting.handler.js:ro"
    -v "$PATCH_DIR/index.js:/app/api/build/index.js:ro"
    -v "$PATCH_DIR/session.service.js:/app/api/build/services/session.service.js:ro"
    -v "$ENTRYPOINT_SRC:/usr/local/bin/steel-proxy-entrypoint.sh:ro"
  )

  if [ -n "$proxy_url" ]; then
    args+=(-e "PROXY_URL=$proxy_url")
    if [ -s "$CA_FILE" ]; then
      local spki
      spki="$(ca_spki_hash)"
      [ -n "$spki" ] || {
        echo "failed to compute CA SPKI hash from $CA_FILE" >&2
        exit 1
      }
      args+=(
        -v "$CA_FILE:/run/steel-proxy-ca.crt:ro"
        -e STEEL_PROXY_CA=/run/steel-proxy-ca.crt
        -e NODE_EXTRA_CA_CERTS=/run/steel-proxy-ca.crt
        -e "CHROME_ARGS=--ignore-certificate-errors-spki-list=$spki"
      )
    fi
  fi

  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  docker run "${args[@]}" \
    --entrypoint /usr/bin/tini \
    "$STEEL_IMAGE" -- /usr/local/bin/steel-proxy-entrypoint.sh >/dev/null
  wait_health
}

status() {
  local proxy_url=""
  if [ -s "$PROXY_FILE" ]; then
    proxy_url="$(head -n 1 "$PROXY_FILE" | tr -d '\r\n')"
  fi
  echo "proxy_url=${proxy_url:-<disabled>}"
  if [ -s "$CA_FILE" ]; then
    echo "ca_cert=$CA_FILE (present)"
  else
    echo "ca_cert=<none>"
  fi
  if command -v docker >/dev/null 2>&1 && docker inspect "$CONTAINER" >/dev/null 2>&1; then
    local env_dump
    env_dump="$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$CONTAINER")"
    echo "container_status=$(docker inspect -f '{{.State.Status}}' "$CONTAINER")"
    echo "container_proxy=$(printf '%s\n' "$env_dump" | sed -n 's/^PROXY_URL=//p' | head -n 1)"
    if printf '%s\n' "$env_dump" | grep -q '^STEEL_PROXY_CA='; then
      echo "container_ca=trusted"
    else
      echo "container_ca=<none>"
    fi
  else
    echo "container_status=<not created>"
  fi
}

case "${1:-}" in
  apply) apply ;;
  status) status ;;
  *)
    echo "usage: $0 apply|status" >&2
    exit 2
    ;;
esac
