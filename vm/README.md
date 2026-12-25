# Two-VM Cloud Hypervisor setup

Host-side implementation of `two-vm-plan.md`:

- **pi VM** (`192.168.50.10`, 2 vCPU / 2 GB / 10 GB): pi agent + `bctl`, host
  pi config directory mounted via virtio-fs at `/home/ubuntu/.pi/agent`, and the
  host LLM wiki directory (`vm/pi/docs`) mounted at `/home/ubuntu/docs`.
- **chrome VM** (`192.168.50.11`, 3 vCPU / 4 GB / 12 GB): Docker running the
  pinned Steel Browser combined image (`3000` API+UI, `9223` raw CDP proxy).

Both VMs boot from the Ubuntu 24.04 cloud image and get static IPs on the host
bridge `ch-br0` (`192.168.50.1/24`).

## Layout

```
base/ubuntu-24.04-cloudimg.raw   converted base image
base/noble-server-cloudimg-amd64.img  downloaded qcow2 source (if present)
keys/debug_key{,.pub}            debug SSH key used from this container/task
keys/user_key.pub                optional user SSH public key for ubuntu
bin/bctl                         built bctl binary, synced into the mounted pi config bin/
nftables.nft                     template rendered into run/nftables.nft
Taskfile.yml                     host lifecycle entry point (go-task)
scripts/                         implementation scripts used by Taskfile
{pi,chrome}/provision.sh         provisioning scripts embedded by cloud-init
{pi,chrome}/{user-data,meta-data,network-config}   rendered cloud-init files
{pi,chrome}/{disk.raw,seed.img,serial.log}         generated runtime files
pi/docs/                         LLM wiki shared with the pi VM (raw/ + wiki/)
run/                             pids, API/virtiofsd sockets, rendered nftables
```

Persistent host state is limited to the mounted pi config directory
(`PI_CONFIG_HOST_DIR`, default `vm/pi-config/` inside this repo), the mounted
LLM wiki directory (`PI_DOCS_HOST_DIR`, default `vm/pi/docs/` inside this repo),
optional Steel volumes inside the chrome VM disk, `keys/`, the optional Steel
proxy config in `vm/proxy/`, and the proxy CA under `vm/chrome/proxy/` (both
gitignored). VMs are disposable. `vm/pi-config/` is created locally and its
contents are gitignored (credentials, sessions, model cache, and binaries);
only its `.gitignore` is tracked. `vm/pi/docs/` is the tracked LLM wiki
(`AGENTS.md` schema, `raw/` immutable sources, `wiki/` LLM-maintained pages).

## Host prerequisites

- `cloud-hypervisor` + `ch-remote` in `/workspace` (override with `CH_BIN`,
  `CH_REMOTE`) and EDK2 UEFI firmware at `/workspace/CLOUDHV.fd` (`FIRMWARE`).
  The Ubuntu 24.04 cloud image uses GRUB 2.12, which loads the initrd via the
  EFI `LoadFile2` protocol; the legacy rust `hypervisor-fw` does not implement
  the required EFI boot services and panics with `VFS: Cannot open root device`.
  Download the pinned x86-64 firmware with:

  ```bash
  curl -fL -o /workspace/CLOUDHV.fd \
    https://github.com/cloud-hypervisor/edk2/releases/download/ch-97eeb7b09/CLOUDHV.fd
  ```
- `task` (go-task), `qemu-img`, `cloud-localds` (`cloud-image-utils`),
  `iproute2`, `nftables`, `iptables` (used for a top-of-FORWARD jump chain so
  Docker/UFW's `FORWARD` policy `DROP` does not block VM traffic), `virtiofsd`,
  Tailscale, and `/dev/kvm` access.
  On Ubuntu 24.04 install virtiofsd with
  `sudo apt-get install -y virtiofsd` (binary at `/usr/libexec/virtiofsd` or
  `/usr/lib/qemu/virtiofsd`; the scripts search both). On distros without the
  package, build the Rust `virtiofsd` from
  `https://gitlab.com/virtio-fs/virtiofsd.git` and either install it in PATH or
  set `VIRTIOFSD_BIN=/path/to/virtiofsd`.
- `sudo` for network/virtiofsd commands when running as a non-root user.
- Ubuntu 24.04 cloud image:

  ```bash
  curl -fL -o base/noble-server-cloudimg-amd64.img \
    https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img
  qemu-img convert -p -f qcow2 -O raw \
    base/noble-server-cloudimg-amd64.img base/ubuntu-24.04-cloudimg.raw
  ```

  (`vm:up` auto-converts the qcow2 if the `.raw` is missing.)

- Tailscale subnet router on the host:

  ```bash
  sudo sysctl -w net.ipv4.ip_forward=1
  sudo tailscale up --advertise-routes=192.168.50.0/24
  ```

  Approve the advertised route in the Tailscale admin console (or configure
  autoApprovers). Restrict tailnet clients in the ACL to SSH `22` and Steel UI
  `3000` on `192.168.50.11` (and SSH `22` on `192.168.50.10`), denying `9223`
  from the tailnet. This repository does not manage the tailnet ACL.

- Routing the VMs' internet traffic through an exit node (e.g. a Mullvad exit
  node) while keeping the VMs reachable:

  The VMs sit behind the host subnet router, so enable the exit node on the
  **host**, not on the device you SSH from. The host nftables rules masquerade
  `192.168.50.0/24` out `tailscale0` and allow `ch-br0` <-> `tailscale0`
  forwarding, so VM traffic exits through the tunnel.

  ```bash
  sudo tailscale up --advertise-routes=192.168.50.0/24 \
    --exit-node=<mullvad-exit-node-ip> \
    --exit-node-allow-lan-access=true
  ```

  `--exit-node-allow-lan-access` is required: without it, Tailscale's exit-node
  policy routing captures `192.168.50.0/24` into the tunnel too, so the host can
  no longer reach the VMs and SSH times out. The flag keeps a local-subnet
  exception while all other internet traffic continues through the exit node.
  Also leave the exit node off on any client that needs to reach the VMs over
  the `192.168.50.0/24` subnet route (a client-side exit node combined with
  accepted subnet routes is a known Tailscale failure mode).

- Optional user key: place your public key at `keys/user_key.pub` before the
  first `task vm:recreate VM=all`; it is added alongside `keys/debug_key.pub`.

## Usage

Run all tasks from this directory (`/workspace/vm` on the host):

```bash
task vm:up                         # create missing disks/seeds, setup net, start VMs
task vm:status                     # show VMs, virtiofsd, bridge, nftables
task chat                          # ensure Steel session, attach bctl, start pi in VM1
task chat -- --continue            # same, passing extra args through to pi
task ssh:pi                        # SSH into VM1 as ubuntu
task ssh:pi -- sudo cat /var/log/provision.log
task ssh:chrome                    # SSH into VM2 as ubuntu
task proxy:on PROXY=http://192.168.50.1:8080 CA=/path/to/proxy-ca.pem
task proxy:status                  # show Steel proxy/CA state
task proxy:off                     # stop forcing the proxy and untrust the CA
task vm:down                       # graceful shutdown + teardown host net
task vm:recreate VM=all            # rebuild both disks/seeds from scratch
task vm:recreate VM=chrome         # rebuild only chrome VM (pi keeps running)
task logs:pi                       # tail serial log
task logs:chrome
```

From this pi container (needs host nftables Docker-bridge forwarding, already in
`nftables.nft`), since `/workspace/vm` is shared:

```bash
ssh -i /workspace/vm/keys/debug_key ubuntu@192.168.50.10
ssh -i /workspace/vm/keys/debug_key ubuntu@192.168.50.11
```

## Forcing Steel through a proxy (Burp, Caido, etc.)

`task proxy:on` configures Steel Browser so every browser session (and Steel's
own timezone lookup) goes through the given proxy, and installs the proxy's CA
certificate into the container's system, Node, and Chromium/NSS trust stores.

```bash
# Export the proxy CA from Burp/Caido as PEM (`.pem`/`.crt`) or DER (`.der`)
# and put it in vm/chrome/proxy/ (login-shell dotfiles are ignored). The first
# ca.pem/ca.crt/ca.der or *.pem/*.crt/*.cer/*.der in that folder is picked up.
cp /path/to/burp-ca.pem vm/chrome/proxy/
task proxy:on PROXY=http://192.168.50.1:8080

# Or point at a CA file explicitly; it is normalized to vm/chrome/proxy/ca.crt:
task proxy:on PROXY=http://192.168.50.1:8080 CA=/path/to/caido-ca.pem

# Reuse the saved proxy/CA:
task proxy:on
task proxy:status
task proxy:off
```

Notes:

- The proxy must be reachable **from the chrome VM** (`192.168.50.11`). A proxy
  on the host must listen on the bridge/Tailscale interface (e.g.
  `192.168.50.1:8080`), not only `127.0.0.1`. A proxy on a tailnet device needs
  its Tailscale IP/port.
- `PROXY_URL` may include credentials (`http://user:pass@host:port`) and may use
  `http`, `https`, `socks4`, or `socks5` schemes. Bare `host:port` means `http://`.
- With HTTPS interception enabled in Burp/Caido, the CA certificate is required;
  `proxy:on` warns if none is present. The CA is stored at
  `vm/chrome/proxy/ca.crt` and the proxy URL under `vm/proxy/` on the host, so
  `vm:recreate VM=chrome` re-applies them.
- Enabling/disabling recreates the `steel-browser` container, which drops the
  current Steel session and `bctl` CDP attachment. Run `task chat` (or create a
  session and re-attach `bctl`) afterwards.

## Wiki / documentation

The pi VM sees `vm/pi/docs/` at `/home/ubuntu/docs`. Its `AGENTS.md` is the
LLM Wiki schema, and the global pi instructions point at it. Example prompt:

```text
Ingest /home/ubuntu/docs/raw/my-article.md into the wiki and update the index and log.
```

- `raw/` — immutable sources you add (the VM can also read them).
- `wiki/` — LLM-written markdown; edit these freely from the host or Obsidian.
- `wiki/index.md` — catalog updated on every ingest.
- `wiki/log.md` — append-only chronological log.

Edits are live on the host (virtio-fs), so docs persist across
`task vm:recreate VM=pi` and can be committed with the repo.

## Provisioning notes

- Cloud-init applies static netplan config by MAC, grows the root partition,
  installs basic packages, and runs `/usr/local/sbin/provision.sh` (log at
  `/var/log/provision.log` inside the VM).
- **pi VM**: installs Node 22 + `@earendil-works/pi-coding-agent@1.11.0`,
  mounts `pi-config` at `/home/ubuntu/.pi/agent` and `pi-docs` at
  `/home/ubuntu/docs` (both fstab entries with `nofail`), and symlinks `bctl`
  from the mounted config `bin/` into `/usr/local/bin`. The wiki follows the
  LLM Wiki format: `/home/ubuntu/docs/AGENTS.md` is the schema, `raw/` holds
  immutable sources, and `wiki/` holds LLM-maintained pages plus `index.md`
  and `log.md`.
  `vm:up` copies `bin/bctl` (if built) into `$PI_CONFIG_HOST_DIR/bin/bctl`
  and syncs `web-hbot` skills (`.agents/skills/*` and
  `tools/chrome-agent/skills/bctl`) into `$PI_CONFIG_HOST_DIR/skills/`.
- **chrome VM**: installs Docker, pulls the pinned Steel image
  `ghcr.io/steel-dev/steel-browser@sha256:024ff01ae9f92cd953a8d287ce5dee4bbd9bf5e3453f7e472bb581362cee713d`,
  and runs it with `--restart unless-stopped` on ports `3000`/`9223` via
  `/usr/local/sbin/steel-proxy.sh` (which also applies the local view patch and
  optional `PROXY_URL`/CA settings from `/etc/steel-proxy/`).
- Starting a Steel session (required before `bctl attach`):

  ```bash
  curl -fsS -X POST http://192.168.50.11:3000/v1/sessions \
    -H 'Content-Type: application/json' -d '{}'
  ```

  Then inside the pi VM:

  ```bash
  bctl --session steel attach --cdp 192.168.50.11:9223
  ```

  `task chat` automates both steps (creates/reuses a live Steel session,
  re-attaches `bctl --session steel`, then starts `pi` interactively in the pi
  VM; extra arguments are forwarded to `pi`).
