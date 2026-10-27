#!/usr/bin/env bash
# Run from a trusted interactive terminal: sudo bash /home/luan/projects/ops/update-vps-host.sh
# Docker may restart. This script does not change SSH, firewall or networking configuration.
set -Eeuo pipefail
[[ $(id -u) == 0 ]] || { echo 'Run this script with sudo in an interactive terminal.' >&2; exit 1; }
[[ $(. /etc/os-release; echo "$VERSION_ID") == 26.04 ]] || { echo 'Expected Ubuntu 26.04; refusing.' >&2; exit 1; }
sshd -t
sshd -T | awk '$1 ~ /^(port|permitrootlogin|passwordauthentication|pubkeyauthentication)$/ {print}'
if command -v ufw >/dev/null; then ufw status verbose; fi
apt-get update
if [[ "${VPS_UPDATE_NONINTERACTIVE:-0}" == 1 ]]; then
  export DEBIAN_FRONTEND=noninteractive
  export NEEDRESTART_MODE=a
  apt-get -y -o Dpkg::Options::=--force-confold --with-new-pkgs upgrade
else
  apt-get -o Dpkg::Options::=--force-confold --with-new-pkgs upgrade
fi
sshd -t
docker version
docker compose version
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
if [[ -f /var/run/reboot-required ]]; then
  echo 'Reboot required: schedule sudo reboot, then run ops/verify-vps.sh.'
fi
echo 'Review IPv4/IPv6 INPUT and Docker FORWARD rules before changing firewall policy.'
echo 'Expected public listeners: SSH 2277, HTTP 80, HTTPS 443; other application ports remain on loopback.'
