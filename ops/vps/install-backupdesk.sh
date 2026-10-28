#!/usr/bin/env bash
# Install root-owned execution copies; source checkout remains editable by its owner.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo 'Run this installer as root.' >&2; exit 1; }
umask 077
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
age_source="${BACKUPDESK_AGE:-/home/luan/.local/bin/age}"
[[ -x "$age_source" ]] || { echo 'Set BACKUPDESK_AGE to the trusted age executable.' >&2; exit 1; }
original_allow=$(sshd -T | awk '$1 == "allowusers" {print $2}' | sort -u)
getent group backupdesk-readers >/dev/null || groupadd --system backupdesk-readers
id vps-backup-reader >/dev/null 2>&1 || useradd --system --gid backupdesk-readers --home-dir /backups --shell /usr/sbin/nologin vps-backup-reader
install -d -o root -g root -m 755 /usr/local/lib/backupdesk /etc/backupdesk /srv/backupdesk
if [[ "$(readlink -f "$age_source")" != /usr/local/lib/backupdesk/age ]]; then
  install -o root -g root -m 755 "$age_source" /usr/local/lib/backupdesk/age
fi
install -d -o root -g backupdesk-readers -m 750 /srv/backupdesk/backups
install -d -o root -g root -m 700 /var/lib/backupdesk
install -d -o root -g root -m 755 /etc/ssh/authorized_keys
install -o root -g root -m 755 "$source_dir/backupdesk_server.py" /usr/local/lib/backupdesk/backupdesk_server.py
install -o root -g root -m 755 "$source_dir/vps-backup.sh" /usr/local/lib/backupdesk/vps-backup.sh
install -o root -g root -m 755 "$source_dir/backupdesk-admin.py" /usr/local/lib/backupdesk/backupdesk-admin.py
if [[ ! -f /etc/backupdesk/config.json ]]; then
  echo 'Install /etc/backupdesk/config.json from the documented allowlist before enabling the timer.'
fi
previous=$(mktemp /etc/ssh/sshd_config.d/.backupdesk-before.XXXXXXXX)
had_previous=0
if [[ -f /etc/ssh/sshd_config.d/20-backupdesk.conf ]]; then
  cp /etc/ssh/sshd_config.d/20-backupdesk.conf "$previous"
  had_previous=1
fi
restore_ssh() {
  if (( had_previous )); then cp "$previous" /etc/ssh/sshd_config.d/20-backupdesk.conf; else rm -f /etc/ssh/sshd_config.d/20-backupdesk.conf; fi
  rm -f "$previous"
}
trap restore_ssh ERR
# Preserve every existing administrator pattern explicitly. With no allowlist,
# leave access unrestricted globally and restrict only the dedicated account.
if [[ -n "$original_allow" ]]; then
  printf 'AllowUsers %s\n' "$(printf '%s\nvps-backup-reader\n' "$original_allow" | sort -u | paste -sd ' ' -)" >/etc/ssh/sshd_config.d/20-backupdesk.conf
else
  : >/etc/ssh/sshd_config.d/20-backupdesk.conf
fi
cat >>/etc/ssh/sshd_config.d/20-backupdesk.conf <<'SSH'
Match User vps-backup-reader
    ChrootDirectory /srv/backupdesk
    ForceCommand internal-sftp -R -d /backups
    AuthorizedKeysFile /etc/ssh/authorized_keys/%u
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AuthenticationMethods publickey
    DisableForwarding yes
    PermitTTY no
    PermitUserRC no
Match all
SSH
/usr/sbin/sshd -t
effective_allow=$(sshd -T | awk '$1 == "allowusers" {print $2}')
while IFS= read -r administrator; do
  [[ -z "$administrator" ]] || grep -Fxq -- "$administrator" <<<"$effective_allow"
done <<<"$original_allow"
systemctl reload ssh
trap - ERR
rm -f "$previous"
cat >/etc/systemd/system/backupdesk-publish.service <<'SERVICE'
[Unit]
Description=Encrypted application backups and restricted BackupDesk export
After=docker.service
Requires=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/lib/backupdesk/backupdesk_server.py
UMask=0077
TimeoutStartSec=30min
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=7
SERVICE
cat >/etc/systemd/system/backupdesk-publish.timer <<'TIMER'
[Unit]
Description=Publish daily encrypted BackupDesk batches
[Timer]
OnCalendar=*-*-* 03:45:00 Europe/Berlin
Persistent=true
Unit=backupdesk-publish.service
[Install]
WantedBy=timers.target
TIMER
systemctl daemon-reload
echo 'Installed. Validate configuration and run the service before migrating the general backup cron entry.'
