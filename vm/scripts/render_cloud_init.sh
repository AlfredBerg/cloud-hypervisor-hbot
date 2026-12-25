#!/usr/bin/env bash
# Render per-VM cloud-init user-data/meta-data/network-config from the checked-in
# provision scripts and authorized keys.
set -euo pipefail

VM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
vm="${1:-}"
[ -n "$vm" ] || { echo "usage: $0 pi|chrome" >&2; exit 2; }

case "$vm" in
  pi)
    hostname="pi-vm"
    ip="192.168.50.10"
    mac="12:34:56:78:90:10"
    ;;
  chrome)
    hostname="chrome-vm"
    ip="192.168.50.11"
    mac="12:34:56:78:90:11"
    ;;
  *)
    echo "unknown VM: $vm" >&2
    exit 2
    ;;
esac

dir="$VM_ROOT/$vm"
[ -f "$dir/provision.sh" ] || { echo "missing $dir/provision.sh" >&2; exit 1; }
debug_pub="$VM_ROOT/keys/debug_key.pub"
[ -f "$debug_pub" ] || { echo "missing $debug_pub" >&2; exit 1; }

auth_yaml=""
for pub in "$debug_pub" "$VM_ROOT/keys/user_key.pub"; do
  [ -f "$pub" ] || continue
  key="$(tr -d '\r' <"$pub" | head -n 1 | sed 's/[[:space:]]*$//')"
  [ -n "$key" ] || continue
  auth_yaml="${auth_yaml}      - ${key}"$'\n'
done

provision_indented="$(sed 's/^/      /' "$dir/provision.sh")"

extra_write_files=""
if [ "$vm" = "chrome" ]; then
  steel_proxy_indented="$(sed 's/^/      /' "$VM_ROOT/chrome/steel-proxy.sh")"
  steel_entrypoint_indented="$(sed 's/^/      /' "$VM_ROOT/chrome/steel-entrypoint.sh")"
  extra_write_files="  - path: /usr/local/sbin/steel-proxy.sh
    owner: root:root
    permissions: '0755'
    content: |
$steel_proxy_indented
  - path: /usr/local/bin/steel-proxy-entrypoint.sh
    owner: root:root
    permissions: '0755'
    content: |
$steel_entrypoint_indented"

  if [ -f "$VM_ROOT/proxy/enabled" ] && [ -f "$VM_ROOT/proxy/config" ]; then
    proxy_url="$(head -n 1 "$VM_ROOT/proxy/config" | tr -d '\r\n')"
    if [ -n "$proxy_url" ]; then
      extra_write_files="${extra_write_files}
  - path: /etc/steel-proxy/proxy-url
    owner: root:root
    permissions: '0644'
    content: |
      ${proxy_url}"
      if [ -f "$VM_ROOT/chrome/proxy/ca.crt" ]; then
        ca_b64="$(base64 -w0 "$VM_ROOT/chrome/proxy/ca.crt")"
        extra_write_files="${extra_write_files}
  - path: /etc/steel-proxy/ca.crt
    owner: root:root
    permissions: '0644'
    encoding: b64
    content: ${ca_b64}"
      fi
    fi
  fi
fi

cat >"$dir/user-data" <<EOF
#cloud-config
hostname: $hostname
preserve_hostname: false
manage_etc_hosts: true

users:
  - name: ubuntu
    groups: [sudo, adm]
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys:
$auth_yaml

ssh_pwauth: false
disable_root: true
package_update: true
packages:
  - ca-certificates
  - curl
  - git
  - jq
  - tmux

growpart:
  mode: auto
  devices: ['/']
  ignore_growroot_disabled: false
resize_rootfs: true

write_files:
  - path: /usr/local/sbin/provision.sh
    owner: root:root
    permissions: '0755'
    content: |
$provision_indented
$extra_write_files

runcmd:
  - [ sh, -c, "/usr/local/sbin/provision.sh > /var/log/provision.log 2>&1" ]
  - [ sh, -c, "date > /var/tmp/provision.state" ]
EOF

cat >"$dir/meta-data" <<EOF
instance-id: ${hostname}-$(date +%Y%m%d%H%M%S)
local-hostname: $hostname
EOF

cat >"$dir/network-config" <<EOF
version: 2
ethernets:
  ens3:
    match:
      macaddress: "$mac"
    dhcp4: false
    addresses:
      - $ip/24
    routes:
      - to: default
        via: 192.168.50.1
    nameservers:
      addresses: [1.1.1.1, 8.8.8.8]
EOF

echo "rendered cloud-init for $vm ($hostname, $ip)"
