#!/usr/bin/env bash
# Focused update: existing publisher only; no SSH changes or application restarts.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo 'Run as root.' >&2; exit 1; }
[[ $# == 2 && $1 == --identity ]] || { echo 'Usage: deploy-backupdesk-update.sh --identity /private/backup.age-key' >&2; exit 1; }
identity=$2
[[ -f "$identity" && ! -L "$identity" ]] || { echo 'A regular existing age identity is required.' >&2; exit 1; }
umask 077
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
execution_dir=/usr/local/lib/backupdesk
state=$(systemctl show backupdesk-publish.service -p ActiveState --value)
[[ $state == inactive || $state == failed ]] || { echo 'Wait for the active publisher to finish.' >&2; exit 1; }
rollback="/var/lib/backupdesk/before-dealwatch-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -m 700 "$rollback"
files=(backupdesk_server.py vps-backup.sh backupdesk_dealwatch.py verify-dealwatch-backup.py)
for name in "${files[@]}"; do
  [[ -f "$source_dir/$name" && ! -L "$source_dir/$name" ]]
  if [[ -e "$execution_dir/$name" ]]; then cp -p -- "$execution_dir/$name" "$rollback/$name"; fi
done
# Restore execution copies only if installation or preflight fails, before publication.
restore_installation() {
  for name in "${files[@]}"; do
    if [[ -f "$rollback/$name" ]]; then cp -p -- "$rollback/$name" "$execution_dir/$name";
    else rm -f -- "$execution_dir/$name"; fi
    rm -f -- "$execution_dir/$name.new"
  done
}
trap restore_installation ERR
for name in "${files[@]}"; do
  install -o root -g root -m 755 "$source_dir/$name" "$execution_dir/$name.new"
  mv -f -- "$execution_dir/$name.new" "$execution_dir/$name"
done
python3 "$execution_dir/backupdesk_server.py" --wait-ready
trap - ERR
# If capture or verification fails, retain the updated backward-compatible reader
# and preserve every source/export. Investigate; do not erase extended batches.
systemctl start backupdesk-publish.service
python3 - "$identity" <<'PY'
import json,subprocess,sys
from pathlib import Path
config=json.loads(Path('/etc/backupdesk/config.json').read_text())
export=Path(config['export'])
batches=sorted(p for p in export.iterdir() if p.is_dir() and not p.is_symlink() and len(p.name)==16 and p.name[:8].isdigit())
latest=batches[-1]
assert (latest/'dealwatch.tar.gz.age').is_file(), 'New batch is missing DealWatch'
subprocess.run(['python3','/usr/local/lib/backupdesk/verify-dealwatch-backup.py',
                '--archive',str(latest/'dealwatch.tar.gz.age'),'--identity',sys.argv[1],
                '--age',config['age']],check=True)
print(json.dumps({'deploymentVerified':True,'batchId':latest.name,'applicationRestarts':0}))
PY
printf 'Execution copies saved in %s\n' "$rollback"
