#!/bin/sh
# Provision VM2 ("chrome"): install Docker and run the pinned Steel Browser
# combined image, publishing Steel's unauthenticated ports on the VM bridge.
set -eux
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y ca-certificates curl gnupg

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  >/etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker

STEEL_IMAGE="ghcr.io/steel-dev/steel-browser@sha256:024ff01ae9f92cd953a8d287ce5dee4bbd9bf5e3453f7e472bb581362cee713d"
docker pull "$STEEL_IMAGE"

docker volume create steel-logs >/dev/null
docker volume create steel-exports >/dev/null
docker rm -f steel-browser >/dev/null 2>&1 || true
docker run -d \
  --name steel-browser \
  --restart unless-stopped \
  --shm-size=1g \
  -p 0.0.0.0:3000:3000 \
  -p 0.0.0.0:9223:9223 \
  -e DOMAIN=192.168.50.11:3000 \
  -e CDP_DOMAIN=192.168.50.11:9223 \
  -e CHROME_HEADLESS=true \
  -e LOG_STORAGE_ENABLED=true \
  -e LOG_STORAGE_PATH=/data/logs/browser-logs.duckdb \
  -v steel-logs:/data/logs \
  -v steel-exports:/tmp/steel-browser-exports \
  "$STEEL_IMAGE"

# Work around the Steel 0.5.6 live-view bug: the session player connects to
# /v1/sessions/cast, but casting.handler.ts expects /v1/sessions/<id>/cast and
# rejects the request ("Cast Session cast?tabInfo=true not found"). Since Steel
# has one active session, accept the /v1/sessions/cast route for that session.
docker cp steel-browser:/app/api/build/plugins/browser-socket/casting.handler.js /tmp/casting.handler.js
python3 - <<'PYPATCH'
from pathlib import Path
p = Path("/tmp/casting.handler.js")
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
    p.write_text(s.replace(old, new, 1))
elif "Cast Session not found" not in s:
    raise SystemExit("unexpected casting.handler.js; refusing to start unpatched Steel")
PYPATCH
docker cp /tmp/casting.handler.js steel-browser:/app/api/build/plugins/browser-socket/casting.handler.js
rm -f /tmp/casting.handler.js
docker restart steel-browser >/dev/null

echo "waiting for Steel health endpoint..."
i=0
while [ "$i" -lt 30 ]; do
  if curl -fsS http://192.168.50.11:3000/v1/health >/dev/null 2>&1; then
    echo "Steel is healthy"
    exit 0
  fi
  i=$((i + 1))
  sleep 2
done
echo "warning: Steel health check did not pass yet" >&2
docker ps --filter name=steel-browser >&2 || true
exit 0
