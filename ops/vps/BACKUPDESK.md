# BackupDesk server export

BackupDesk downloads encrypted files through the existing SSH listener. It has no
HTTP endpoint, remote command execution or ability to write/delete server backups.
The Windows source is a separate `BoniLuan/vps-backup-desktop` repository.

## Installed layout

- Root-owned executables: `/usr/local/lib/backupdesk`.
- Root-owned, mode-0600 path/config allowlist: `/etc/backupdesk/config.json`.
- Private work/lock directory: `/var/lib/backupdesk`.
- Root-owned SSH chroot: `/srv/backupdesk`; group-readable export: `/backups` inside it.
- Dedicated user/group: `vps-backup-reader` / `backupdesk-readers`.
- Public client keys: `/etc/ssh/authorized_keys/vps-backup-reader`, root-owned 0644.

The publisher creates data backups with the existing script as `luan`. It then
captures allowlisted configuration directly into an encrypted tar stream, verifies
the data checksums and copies completed ciphertext into an atomic export batch.
Export copies add disk usage, independently of the existing private archives.
Both source and export retain 30 days. The PC keeps its own history indefinitely.

The essentials archive includes application environment/configuration, Relay master
keys and demo state/secrets, Lume secrets, Vigil credentials, TLS/Certbot state and a
sanitized inventory of Compose-managed containers. It excludes the age decryption
identity, host/client SSH private keys, dependency caches and monitoring history.
Stable configuration/keyring hashes are checked across capture; concurrent
configuration changes fail publication. Live receiver state belongs separately in
`mutable` as explicit regular files. Each is read from a stable inode into memory,
with bounded retry for in-place changes, and streamed into encryption. Atomic file
replacement does not invalidate the old inode snapshot. Mutable snapshots are
limited to 16 MiB per file and must not overlap guarded sources.
Database snapshots are individually
consistent, not one coordinated transaction across all projects.

## Install and schedule

Run `sudo bash install-backupdesk.sh` from this directory. This installs execution
copies, validates/reloads the SFTP Match block and creates the service/timer without
enabling it. The installer preserves every existing AllowUsers administrator entry,
validates the resulting configuration and restores the old drop-in if validation fails.

Create `/etc/backupdesk/config.json` with mode 0600. Required fields:

| Field | Value |
|---|---|
| `source` | Existing private directory of complete data batches |
| `export` | `/srv/backupdesk/backups` |
| `group` | `backupdesk-readers` |
| `lock` | `/var/lib/backupdesk/publish.lock` |
| `work` | `/var/lib/backupdesk` |
| `backupUser` | Existing Docker-capable backup operator |
| `dataScript` | `/usr/local/lib/backupdesk/vps-backup.sh` |
| `age` | `/usr/local/lib/backupdesk/age`, the root-owned execution copy |
| `recipient` | Public age recipient file |
| `essentials` | Explicit absolute paths to required config, keyring, secret and certificate sources |
| `mutable` | Optional regular live-state files, such as Relay's `receipts.json`; never keyrings or configuration directories |

Never include the private age identity or a whole home/config directory. Validate
every allowlisted path. Keep live runtime secrets and this deployment config out of Git.
Use resolved paths for top-level essentials sources. Nested symlinks are accepted
only when their targets are covered by the explicit allowlist; internal certificate
links retain their archived targets. External and dangling links fail publication.
The installer copies the existing trusted age binary; set `BACKUPDESK_AGE` if it is
not at the default operator path. Root execution rejects writable or non-root-owned
configuration and execution files.

```sh
sudo python3 /usr/local/lib/backupdesk/backupdesk_server.py --backfill
sudo systemctl start backupdesk-publish.service
sudo journalctl -u backupdesk-publish.service -n 20 --no-pager
sudo systemctl enable --now backupdesk-publish.timer
systemctl list-timers backupdesk-publish.timer
```

Only after a successful full batch, remove the general user-cron line marked
`# encrypted-vps-application-backup`, preserving all other jobs including Vigil's
03:15 backup. The timer runs at 03:45 Europe/Berlin, catches missed scheduled runs,
and logs success/failure to the journal. A preflight waits up to five minutes for
all six data-source containers to be running and healthy. Failed attempts retry after
60 seconds, with a start-rate limit of five attempts per 15 minutes. No application
restarts are required. The tracked systemd templates are under `systemd/`.

Historical data batches are exported as `legacy-data-only`; never add a newly
captured configuration archive to a historical batch. Existing published batch IDs
are immutable. Failed staging directories are invisible to clients. Investigate
stale `.partial-*` directories after a killed job before deleting only those directories.

## Enroll the PC

Through your existing trusted administrator connection, export a non-secret profile:

```sh
sudo python3 /usr/local/lib/backupdesk/backupdesk-admin.py profile --host YOUR_VPS_ADDRESS > connection-profile.json
```

Supply that profile to the PC and independently verify its Ed25519 fingerprint.
The Windows app creates and DPAPI-protects its SSH key locally. Transfer only its
public key back through the administrator connection:

```sh
sudo python3 /usr/local/lib/backupdesk/backupdesk-admin.py authorize /path/to/backupdesk-client.pub
```

The authorizer accepts RSA public keys of at least 3072 bits without caller-supplied
SSH options. It adds `restrict` and an operator-controlled comment. Key revocation
means removing the matching public-key line; never delete other enrolled client keys.
The user has no shell, forwarding, Docker membership or sudo rights.

The SSH key is distinct from the age decryption identity. Preserve a protected copy
of the existing `backup.age-key` off the VPS through a separate administrator workflow.
The downloader cannot read it and cannot decrypt backup contents. Do not put that
identity in the export, repository or diagnostic logs.

## Verify and roll back

Run `python3 -m unittest discover -s tests -v` before installing changes. Validate
download/checksum success and denial of upload, delete, shell, forwarding and reads
outside the chroot. Hash verification is not a restoration test.

If the new publisher fails, existing completed exports and private data remain.
Disable only `backupdesk-publish.timer` and restore the saved general cron line;
preserve Vigil's independent job. Reverting SFTP requires validating administrator
access before removing its drop-in and reloading SSH. Do not delete original data,
age identities, certificates or application volumes.
