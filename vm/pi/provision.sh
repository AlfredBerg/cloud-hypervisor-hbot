#!/bin/sh
# Provision VM1 ("pi"): mount the host pi config over virtio-fs and install
# Node 22 + the pi coding agent. bctl is installed from the mounted config dir.
set -eux
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y ca-certificates curl gnupg git jq tmux

# Mount the host pi config directory (virtio-fs tag "pi-config").
install -d -o ubuntu -g ubuntu -m 0755 /home/ubuntu/.pi/agent
if ! grep -q 'pi-config /home/ubuntu/.pi/agent virtiofs' /etc/fstab 2>/dev/null; then
  echo 'pi-config /home/ubuntu/.pi/agent virtiofs defaults,nofail 0 0' >>/etc/fstab
fi
if ! mountpoint -q /home/ubuntu/.pi/agent; then
  mount -t virtiofs pi-config /home/ubuntu/.pi/agent || \
    echo "warning: pi-config virtiofs mount failed; continuing without host config" >&2
fi

# Mount the host docs/wiki directory (virtio-fs tag "pi-docs") at /home/ubuntu/docs.
install -d -o ubuntu -g ubuntu -m 0755 /home/ubuntu/docs
if ! grep -q 'pi-docs /home/ubuntu/docs virtiofs' /etc/fstab 2>/dev/null; then
  echo 'pi-docs /home/ubuntu/docs virtiofs defaults,nofail 0 0' >> /etc/fstab
fi
if ! mountpoint -q /home/ubuntu/docs; then
  mount -t virtiofs pi-docs /home/ubuntu/docs || \
    echo "warning: pi-docs virtiofs mount failed; continuing without docs/wiki" >&2
fi

# Make a bctl binary from the shared config dir available in PATH.
if [ -x /home/ubuntu/.pi/agent/bin/bctl ]; then
  ln -sf /home/ubuntu/.pi/agent/bin/bctl /usr/local/bin/bctl
fi

# Install Node.js 22 (pi requires Node >= 22.19) and the pi coding agent.
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt-get install -y nodejs
node --version
npm install -g @earendil-works/pi-coding-agent@1.11.0
command -v pi

# Report the state of the shared mount for debugging.
if [ -f /home/ubuntu/.pi/agent/auth.json ]; then
  echo "pi config mounted (auth.json present)"
else
  echo "warning: /home/ubuntu/.pi/agent/auth.json not found after mount" >&2
fi
