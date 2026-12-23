# Cloud Hypervisor Quickstart Notes (Ubuntu Focal + SSH + NAT)

Distilled setup notes for booting an Ubuntu 20.04 (Focal) cloud image on Cloud Hypervisor with SSH key-only auth, a static TAP IP, and outbound NAT over Wi-Fi.

## 1. Install Cloud Hypervisor
* **Recommended for testing:** Download the pre-built static binary (`cloud-hypervisor-static` for `x86-64`, `cloud-hypervisor-static-aarch64` for `AArch64`) from the Cloud Hypervisor releases page.
* **Distro packages (OBS):** See `https://github.com/cloud-hypervisor/obs-packaging` for repo setup and package names (`cloud-hypervisor`, firmware/kernel packages).
* **Verify:**
  ```bash
  ./cloud-hypervisor --version
  ls -l /dev/kvm
  ```

## 2. Download Disk Image & Firmware
```bash
wget [https://cloud-images.ubuntu.com/focal/current/focal-server-cloudimg-amd64.img](https://cloud-images.ubuntu.com/focal/current/focal-server-cloudimg-amd64.img)
qemu-img convert -p -f qcow2 -O raw focal-server-cloudimg-amd64.img focal-server-cloudimg-amd64.raw
wget [https://github.com/cloud-hypervisor/rust-hypervisor-firmware/releases/download/0.4.2/hypervisor-fw](https://github.com/cloud-hypervisor/rust-hypervisor-firmware/releases/download/0.4.2/hypervisor-fw)
```

## 3. Build a Key-Only Cloud-Init Seed Image
Requires `cloud-localds` (from `cloud-image-utils` on Debian/Ubuntu; or build a `cidata`-labeled ISO with `genisoimage`/`mkisofs`).

`user-data` (no password login; SSH key only):
```yaml
#cloud-config
users:
  - name: ubuntu
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys:
      - ssh-ed25519 AAAA...your_key_here... user@host
ssh_pwauth: false
```

`meta-data` (bump `instance-id` when re-seeding a fresh disk):
```yaml
instance-id: ch-focal-02
local-hostname: ch-focal
```

`network-config` (match guest interface `ens3` + MAC used in `--net`; use `routes` rather than deprecated `gateway4`):
```yaml
version: 2
ethernets:
  ens3:
    match:
      macaddress: "12:34:56:78:90:ab"
    addresses:
      - 192.168.50.2/24
    routes:
      - to: default
        via: 192.168.50.1
    nameservers:
      addresses: [1.1.1.1, 8.8.8.8]
```

Generate `./ubuntu-cloudinit.img`:
```bash
cloud-localds -N network-config ./ubuntu-cloudinit.img user-data meta-data
```

## 4. Host TAP & NAT Networking
Detect your outbound interface first (in this session it was `wlp0s20f3`, not `eth0`):
```bash
OUT_IFACE=$(ip route show default | awk '/default/ {print $5; exit}')

sudo ip tuntap add dev ch-tap0 mode tap user "$USER"
sudo ip addr add 192.168.50.1/24 dev ch-tap0
sudo ip link set dev ch-tap0 up

sudo sysctl -w net.ipv4.ip_forward=1
sudo iptables -t nat -A POSTROUTING -s 192.168.50.0/24 -o "$OUT_IFACE" -j MASQUERADE
sudo iptables -A FORWARD -i ch-tap0 -o "$OUT_IFACE" -j ACCEPT
sudo iptables -A FORWARD -i "$OUT_IFACE" -o ch-tap0 -m state --state RELATED,ESTABLISHED -j ACCEPT
```

## 5. Boot & Connect
Note: Explicit `image_type=raw` is required on `--disk` entries in newer Cloud Hypervisor releases.

```bash
sudo ./cloud-hypervisor \
  --firmware ./hypervisor-fw \
  --disk path=focal-server-cloudimg-amd64.raw,image_type=raw path=./ubuntu-cloudinit.img,image_type=raw \
  --net tap=ch-tap0,mac=12:34:56:78:90:ab \
  --cpus boot=2 \
  --memory size=1024M \
  --serial tty \
  --console off
```

SSH from the host:
```bash
ssh -i ~/.ssh/id_ed25519 ubuntu@192.168.50.2
```

## Gotchas Encountered
* **`Image type required for disk`:** Add `,image_type=raw` to each `--disk` spec.
* **`ens3` down / no IP on re-boot:** Reset from a fresh `.raw` image and increment `instance-id` so `DataSourceNoCloud` reapplies network config.
* **SSH works, internet/DNS times out:** Check `ip route show default` for the real host uplink (`wlp0s20f3` in this case) and apply `MASQUERADE` + `FORWARD` rules to that interface.
