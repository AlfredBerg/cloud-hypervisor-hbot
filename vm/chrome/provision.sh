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

chmod 0755 /usr/local/sbin/steel-proxy.sh /usr/local/bin/steel-proxy-entrypoint.sh

# Creates the patched Steel container using /etc/steel-proxy config if present,
# waits for health, and keeps the existing live-view patch.
/usr/local/sbin/steel-proxy.sh apply
