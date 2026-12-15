# Prepared BackupDesk update — December 15, 2026

Status: source implementation and synthetic recovery checks complete. **Production
installation and real-batch recovery verification await explicit approval.**
The current live routine still publishes its original six data archives and shared
essentials; DealWatch has its independent same-VPS SQLite snapshots.

## Changes to deploy

| Installed file under `/usr/local/lib/backupdesk` | Change |
|---|---|
| `backupdesk_server.py` | Reject FIFOs without blocking; accept the optional DealWatch artifact while retaining legacy compatibility |
| `vps-backup.sh` | Require a fresh encrypted DealWatch bundle before publishing each new batch |
| `backupdesk_dealwatch.py` | Explicit secrets, online SQLite app/session snapshots and private media capture |
| `verify-dealwatch-backup.py` | Published checksum, age decryption, member hashes and disposable SQLite restore checks |

No changes to SSH, firewall, timers, application images, live data or application
processes are required. The existing 03:45 job includes DealWatch only after this
update. The 02:55 DealWatch local snapshot job remains in place. Source and export
keep their existing retention. Downloaded PC copies remain indefinite.

## Verification already available

```sh
python3 -m unittest discover -s tests -v
bash -n vps-backup.sh install-backupdesk.sh deploy-backupdesk-update.sh
```

The suite covers legacy and extended batches, FIFO rejection, application/session
SQLite recovery, committed WAL data, media checksums and tampering rejection.
These synthetic checks are separate from a real production-batch restore test.

## Deploy after approval

From this directory, with the existing private age identity kept outside Git:

```sh
sudo bash deploy-backupdesk-update.sh --identity /path/to/private/backup.age-key
```

The focused script refuses to install while the publisher is running, preserves
previous execution copies in a root-only rollback directory, atomically replaces
each executable, checks source readiness, starts one real backup, then verifies
the published DealWatch archive. It prints counts and identifiers, never secrets.
A successful run should publish eight artifacts: the original six, DealWatch, and
shared essentials. Historical manifests must remain unchanged.

Confirm the timer remains enabled, service result is success, no extra containers
were created, and all neighboring containers retain their prior state. Record the
new batch ID and verification output privately. Do not mark this document deployed
until that evidence exists. No actual Windows/off-host copy is established by this
server-side operation.

## Failure handling

Installation or readiness failures restore the previous execution copies before
publication. After publication begins, keep the backward-compatible updated
publisher and all completed batches; inspect the journal and fix the capture error.
If urgent, disable only `backupdesk-publish.timer`, investigate and restore scheduling
after validation. Do not revert the old publisher blindly: it does not recognize
the new optional data artifact in source batches. Do not delete new batches to make
old code work. Preserve DealWatch's local cron and Vigil's existing cron.

## Next acceptance steps

After real-batch verification, transfer the rebuilt Windows ZIP and connection
profile through trusted administrator access. Enroll only the PC public key,
perform the first checksum-verified download, enable daily/sign-in execution and
exercise cancellation/resume. Save the age identity separately off-server through
a protected administrator workflow. See the desktop `docs/ACCEPTANCE.md` checklist
and [server recovery precautions](BACKUPDESK.md#deployment-and-recovery-validation).
