# VPS security maintenance

The 2026-10-23 maintenance updates Docker application images in place, retaining
Compose project names, networks, database major versions and persistent volumes.
Upstream images are pinned by version and OCI digest. Application changes were deployed explicitly and are versioned in the six
project repositories. The FinPulse post-commit deployment hook is skipped when
recording the already deployed maintenance changes.

The tracked source for these installed scripts is `boniluan/ops/vps`. The
operational copies remain at `/home/luan/projects/ops` for the existing cron jobs.
Update both copies when changing a script. Host inventory and the maintenance
report are versioned under `boniluan/docs/vps`. Backup data, private keys,
credentials and detailed private audit logs remain outside Git.

## Verification and host maintenance

Run `bash /home/luan/projects/ops/verify-vps.sh` to check public routes, container
status and the three PHP versions. Vigil's edge intentionally requires Basic
Auth; verify its actual readiness separately inside the API container.

For future host maintenance, use an administrator terminal:

```sh
sudo bash /home/luan/projects/ops/update-vps-host.sh
```

This validates SSH, reports effective SSH settings and UFW state, updates Ubuntu
26.04 packages and the stable Docker packages, and preserves existing config
files. Docker can restart all sites. It does not change SSH/network/firewall
configuration or automatically reboot. If `/var/run/reboot-required` appears,
reboot during the maintenance window and run the verification script again.
The 2026-10-23 audit verified UFW active with default incoming/routed deny, explicit SSH/HTTP/HTTPS allowances in both address families, and the current Docker port publications. Docker forwarding must be reviewed when publishing additional container ports. SSH is on port 2277; public application listeners
are 80 and 443. Database, FPM, Redis and management ports stay private/loopback.

## Encrypted backups

`backupdesk-publish.timer` now orchestrates the general backup at 03:45
Europe/Berlin, separately from Vigil's existing 03:15 cron backup. Its root-owned
execution copies live in `/usr/local/lib/backupdesk`; `vps-backup.sh` remains the
data-dump component, run as the backup operator. It uses a lock, atomic completion, SHA-256 checksums and
30-day retention of its own completed batches. Output is under
`/home/luan/projects/.vps-backups`; failures appear in `backup.log` and leave no
completed batch. Each batch contains:

- custom-format PostgreSQL dumps for FinPulse, Vigil and Relay;
- a transactional MariaDB dump for Lume;
- an online SQLite backup for Sítio, including committed WAL data;
- a Redis replication snapshot.

Encryption uses the existing age recipient at
`/home/luan/.config/lume/backup.age-recipient`. Restore requires the separate
`backup.age-key` in that directory. Never print or commit this identity.

Pre-maintenance backups, encrypted configuration/certificates, consistent
Grafana/Prometheus archives, image pins and validation logs are in the private
`/home/luan/projects/.vps-maintenance/20261023` directory. Grafana/Prometheus
archives are taken during maintenance while those services are stopped; they
are not included in the daily application backup routine.

A checksum validates transport integrity; it does not replace a restore drill.
Restore databases only into disposable containers/networks and test the owning
application against the restored copy. PostgreSQL dumps were actually restored,
SQLite passed `PRAGMA integrity_check`, and Lume's restored database passed API
readiness verification during this maintenance.

The restricted BackupDesk SFTP export is installed at `/srv/backupdesk/backups`.
It includes new essentials/configuration archives and backfilled historical data
batches. Windows enrollment and the first verified copy to the PC are separate
acceptance steps; server export alone is not an off-host backup. Keep the age
identity separately before relying on recovery from loss of this VPS.

See [BackupDesk setup and operation](BACKUPDESK.md) for access restrictions,
key enrollment, the path-only deployment allowlist, scheduling and rollback.

## Recovery

Running images were retained as `vps-backup/<container-name>:20261023`; original
image IDs and Compose configuration paths are in the private inventory.
The missing original FinPulse gateway image was recovered using a container
snapshot before replacement. Restore app selectors and recreate only affected
services with `--no-deps --no-build`, preserving all active Compose overlays.
Database major versions and schemas were not migrated by this maintenance.

Never publicly restore PHP 8.3.33. If the PHP 8.5 deployment fails, put FinPulse
in maintenance until a corrected image passes validation. Do not use global
Docker pruning or `docker compose down -v` on live projects.

SSH effective configuration now comes from `/etc/ssh/sshd_config.d/00-vps-security.conf`: password and keyboard-interactive authentication are disabled, public keys are enabled, root login is disabled, and port 2277 is preserved. This fixes the earlier cloud-init include overriding the main file.

Ubuntu package updates respect normal phased rollout; security updates are not phased. After the 2026-10-23 update, the kernel matched the installed expected kernel and no reboot-required marker was present. The needrestart automatic pass refreshed eligible services; deferred local service/session restarts remain recorded in the maintenance report.


The December 15 DealWatch recovery integration is prepared in source and awaits
production deployment. See [the focused checklist](DEPLOY-BACKUPDESK-DEALWATCH.md)
and [coverage and recovery limits](BACKUPDESK.md#dealwatch-integration-prepared-production-deployment-pending).
