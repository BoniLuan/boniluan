#!/usr/bin/env bash
# Local encrypted application backups. Never prints credentials or database rows.
set -Eeuo pipefail
umask 077
export PATH="/home/luan/.local/bin:$PATH"
backup_root="${VPS_BACKUP_ROOT:-/home/luan/projects/.vps-backups}"
recipient="${VPS_AGE_RECIPIENT:-/home/luan/.config/lume/backup.age-recipient}"
mkdir -p "$backup_root"
chmod 700 "$backup_root"
exec 9>"$backup_root/backup.lock"
flock -n 9 || exit 0
run_dir=$(mktemp -d "$backup_root/.partial-XXXXXXXX")
trap 'rm -rf "$run_dir"' EXIT
for container in finpulse-db-1 vigil-postgres-1 relay-dev-relay-db-1; do
  docker exec "$container" sh -ec 'exec pg_dump -Fc --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"' |
    age -R "$recipient" -o "$run_dir/$container.dump.age"
done
docker exec lume-db-1 sh -ec '
  export MYSQL_PWD="$(cat /run/secrets/root_password)"
  exec mariadb-dump -uroot --databases lume --single-transaction --routines --triggers --events --hex-blob
' | gzip | age -R "$recipient" -o "$run_dir/lume.sql.gz.age"
# SQLite online backup includes committed WAL data without stopping the application.
docker exec sitio-role node --input-type=module -e '
import {DatabaseSync, backup} from "node:sqlite";
import {readFileSync, unlinkSync} from "node:fs";
const source = new DatabaseSync("/app/data/sitio.db", {readOnly: true});
const path = "/tmp/vps-backup-" + process.pid + ".db";
try { await backup(source, path); process.stdout.write(readFileSync(path)); }
finally { source.close(); try { unlinkSync(path); } catch {} }
' | age -R "$recipient" -o "$run_dir/sitio.db.age"
# Also retain Redis state (cooldowns/cache) through a replication snapshot.
docker exec finpulse-redis-1 sh -ec '
  path=$(mktemp /tmp/vps-redis-XXXXXX)
  trap '\''rm -f "$path"'\'' EXIT
  redis-cli --rdb "$path" >/dev/null 2>&1
  cat "$path"
' | age -R "$recipient" -o "$run_dir/redis.rdb.age"
# Both live SQLite databases (application and Telegram session) use online snapshots.
# This explicit recovery bundle also includes secrets and private media.
python3 "$(dirname -- "$0")/backupdesk_dealwatch.py" |
  age -R "$recipient" -o "$run_dir/dealwatch.tar.gz.age"
(cd "$run_dir" && sha256sum *.age > SHA256SUMS)
final="$backup_root/$(date -u +%Y%m%dT%H%M%SZ)"
mv "$run_dir" "$final"
trap - EXIT
# Rotate only complete directories owned by this script after successful creation.
find "$backup_root" -mindepth 1 -maxdepth 1 -type d -name '????????T??????Z' -mtime +30 -exec rm -rf -- {} +
printf 'Encrypted application backup: %s\n' "$final"
