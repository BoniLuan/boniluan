#!/usr/bin/env python3
"""Publish encrypted BackupDesk batches. Configuration contains paths, never secrets."""
import argparse
import contextlib
import datetime as dt
import fcntl
import grp
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

BATCH = re.compile(r"\d{8}T\d{6}Z\Z")
DATA = {
    "finpulse-db-1.dump.age": "finpulse",
    "vigil-postgres-1.dump.age": "vigil",
    "relay-dev-relay-db-1.dump.age": "relay",
    "lume.sql.gz.age": "lume",
    "sitio.db.age": "sitio",
    "redis.rdb.age": "finpulse",
}
OPTIONAL_DATA = {"dealwatch.tar.gz.age": "dealwatch"}
FORBIDDEN = {"backup.age-key", "id_ed25519_github", "ssh_host_ed25519_key", "ssh_host_rsa_key"}
SOURCES = ["finpulse-db-1", "vigil-postgres-1", "relay-dev-relay-db-1", "lume-db-1", "sitio-role", "finpulse-redis-1"]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular file: " + path.name)


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def check_source(source):
    if source.is_symlink() or not BATCH.fullmatch(source.name):
        raise ValueError("Invalid source batch")
    checksums = source / "SHA256SUMS"
    regular(checksums)
    expected = {}
    for line in checksums.read_text().splitlines():
        match = re.fullmatch(r"([a-fA-F0-9]{64})  ([a-zA-Z0-9.-]+)", line)
        if not match or match[2] not in DATA | OPTIONAL_DATA or match[2] in expected:
            raise ValueError("Invalid source checksum list")
        expected[match[2]] = match[1].lower()
    if not set(DATA).issubset(expected):
        raise ValueError("Incomplete source batch")
    for name, checksum in expected.items():
        path = source / name
        regular(path)
        if path.stat().st_size == 0 or digest(path) != checksum:
            raise ValueError("Source integrity failure: " + name)
    return expected


def publish(source, export, essentials=None, group=None):
    """Create immutable-by-convention exports without changing private originals."""
    expected = check_source(source)
    final = export / source.name
    if final.exists():
        if final.is_symlink():
            raise ValueError("Export destination is a symlink")
        existing = json.loads((final / "manifest.json").read_text())
        for artifact in existing["artifacts"]:
            regular(final / artifact["name"])
            if digest(final / artifact["name"]) != artifact["sha256"]:
                raise ValueError("Existing export integrity failure")
        if any(expected[a["name"]] != a["sha256"] for a in existing["artifacts"] if a["name"] in DATA | OPTIONAL_DATA):
            raise ValueError("Source conflicts with an existing export")
        return final
    export.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".partial-", dir=export))
    try:
        artifacts = []
        for name in expected:
            project = (DATA | OPTIONAL_DATA)[name]
            target = staging / name
            shutil.copyfile(source / name, target, follow_symlinks=False)
            if digest(target) != expected[name]:
                raise ValueError("Source changed while copying")
            artifacts.append({"name": name, "project": project, "category": "data",
                              "size": target.stat().st_size, "sha256": expected[name]})
        if essentials:
            target = staging / "essentials.tar.gz.age"
            shutil.copyfile(essentials, target)
            artifacts.append({"name": target.name, "project": "shared", "category": "essentials",
                              "size": target.stat().st_size, "sha256": digest(target), "capturedUtc": now()})
        captured = dt.datetime.strptime(source.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).isoformat()
        manifest = {"schemaVersion": 1, "batchId": source.name, "capturedUtc": captured,
                    "publishedUtc": now(), "coverage": "data-and-essentials" if essentials else "legacy-data-only",
                    "artifacts": artifacts}
        atomic_json(staging / "manifest.json", manifest)
        for file in staging.iterdir():
            os.chmod(file, 0o640)
            if group is not None:
                os.chown(file, 0, group)
            with file.open("rb") as stream:
                os.fsync(stream.fileno())
        os.chmod(staging, 0o750)
        if group is not None:
            os.chown(staging, 0, group)
        staging.rename(final)
        fd = os.open(export, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return final
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def inventory(paths):
    """Fingerprint explicit sources, including symlink metadata, without logging content."""
    result = {}
    roots = [Path(value) for value in paths]
    for root in roots:
        if not root.exists():
            raise ValueError("Required essentials source missing: " + root.name)
        candidates = [root, *sorted(root.rglob("*"))] if root.is_dir() else [root]
        for p in candidates:
            if p.is_symlink():
                target = p.resolve(strict=True)
                if target.name in FORBIDDEN or not any(
                    target == allowed.absolute() or allowed.is_dir() and not allowed.is_symlink() and target.is_relative_to(allowed.resolve())
                    for allowed in roots
                ):
                    raise ValueError("Symlink target is not explicitly covered by the essentials allowlist: " + p.name)
                if p == root:
                    raise ValueError("Use the resolved target as an essentials source: " + p.name)
                result[str(p)] = "link:" + os.readlink(p)
            elif p.is_file():
                result[str(p)] = digest(p)
            elif not p.is_dir():
                raise ValueError("Unsupported essentials source type")
    return result


def mutable_snapshot(path, limit=16 * 1024 * 1024):
    """Read one stable inode in memory; atomic replacement does not invalidate it."""
    path = Path(path)
    if path.name in FORBIDDEN or path.resolve().name in FORBIDDEN:
        raise ValueError("Forbidden private identity in mutable allowlist")
    for _ in range(3):
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
                raise ValueError("Mutable source must be a regular file of at most 16 MiB: " + path.name)
            content = source.read(limit + 1)
            after = os.fstat(source.fileno())
        if len(content) <= limit and len(content) == before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns:
            return content, before.st_mtime
    raise RuntimeError("Mutable source changed during every snapshot attempt: " + path.name)


def add_mutable(archive, paths):
    for value in paths:
        content, modified = mutable_snapshot(value)
        info = tarfile.TarInfo(str(Path(value)).lstrip("/"))
        info.size = len(content)
        info.mode = 0o600
        info.mtime = modified
        archive.addfile(info, io.BytesIO(content))


def capture(config, output):
    paths = config["essentials"]
    before = inventory(paths)
    if any(Path(p).name in FORBIDDEN for p in before):
        raise ValueError("Forbidden private identity in essentials allowlist")
    # No plaintext archive is ever written to disk.
    command = [config["age"], "-R", config["recipient"], "-o", str(output)]
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        with tarfile.open(fileobj=child.stdin, mode="w|gz", dereference=False) as archive:
            for value in paths:
                archive.add(value, arcname=str(Path(value)).lstrip("/"))
            add_mutable(archive, config.get("mutable", []))
            runtime = []
            ids = subprocess.check_output(["docker", "ps", "-q"], text=True).split()
            if ids:
                containers = json.loads(subprocess.check_output(["docker", "inspect", *ids], text=True))
                for container in containers:
                    labels = container["Config"].get("Labels") or {}
                    if not labels.get("com.docker.compose.project"):
                        continue  # Exclude temporary administrator/test helper containers.
                    runtime.append({"name": container["Name"], "image": container["Config"]["Image"], "imageId": container["Image"],
                                    "mounts": container["Mounts"], "compose": {k: v for k, v in labels.items() if k.startswith("com.docker.compose.")}})
            metadata = json.dumps({"capturedUtc": now(), "files": list(before), "mutableFiles": config.get("mutable", []), "runtime": runtime,
                                   "note": "Configuration snapshot; not a coordinated cross-database transaction."}).encode()
            info = tarfile.TarInfo("backupdesk-inventory.json")
            info.size = len(metadata)
            info.mode = 0o600
            archive.addfile(info, io.BytesIO(metadata))
        child.stdin.close()
        if child.wait() != 0:
            raise RuntimeError("Essentials encryption failed")
    except BaseException:
        child.kill()
        child.wait()
        raise
    if inventory(paths) != before:
        raise RuntimeError("Configuration changed during capture; retry required")


def validate_layout(config):
    for value in config.get("mutable", []):
        target = Path(value).resolve()
        for stable in config["essentials"]:
            root = Path(stable)
            if target == root.resolve() or root.is_dir() and target.is_relative_to(root.resolve()):
                raise ValueError("Mutable source overlaps guarded essentials: " + Path(value).name)


def load_config(path):
    regular(path)
    if path.stat().st_mode & 0o022:
        raise ValueError("Configuration must not be group/world writable")
    config = json.loads(path.read_text())
    if os.geteuid() == 0:
        if path.stat().st_uid != 0:
            raise ValueError("Root execution requires root-owned configuration")
        for value in [config["age"], config["dataScript"]]:
            executable = Path(value)
            regular(executable)
            info = executable.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError("Root execution requires root-owned, non-writable execution files")
    validate_layout(config)
    return config


def sources_ready():
    result = subprocess.run(["docker", "inspect", *SOURCES], capture_output=True, text=True, timeout=15)
    if result.returncode:
        return False
    containers = json.loads(result.stdout)
    return len(containers) == len(SOURCES) and all(
        c["State"].get("Running") and c["State"].get("Health", {}).get("Status", "healthy") == "healthy"
        for c in containers
    )


def wait_for_sources(timeout=300, interval=5, check=None, clock=None, sleep=None):
    check, clock, sleep = check or sources_ready, clock or time.monotonic, sleep or time.sleep
    deadline = clock() + timeout
    while True:
        try:
            if check():
                return
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass  # Docker may still be starting; the bounded retry handles it.
        remaining = deadline - clock()
        if remaining <= 0:
            raise RuntimeError("Backup sources did not become healthy before the readiness deadline")
        sleep(min(interval, remaining))


def run(config, backfill=False):
    validate_layout(config)
    export = Path(config["export"])
    source = Path(config["source"])
    group = grp.getgrnam(config["group"]).gr_gid if config.get("group") else None
    export.mkdir(parents=True, exist_ok=True)
    with open(config["lock"], "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Capture keyring hashes before and after the dump as well as during tar creation.
        if not backfill:
            before = inventory(config["essentials"])
            job = subprocess.run(["runuser", "-u", config["backupUser"], "--", "bash", config["dataScript"]],
                                 capture_output=True, text=True, check=True)
            lines = job.stdout.strip().splitlines()
            prefix = "Encrypted application backup: "
            if not lines or not lines[-1].startswith(prefix):
                raise RuntimeError("Data backup did not produce a completed batch")
            batch = Path(lines[-1][len(prefix):])
            if batch.parent.resolve() != source.resolve():
                raise ValueError("Unexpected data backup output")
            with tempfile.TemporaryDirectory(prefix="backupdesk-essentials-", dir=config["work"] ) as work:
                artifact = Path(work) / "essentials.tar.gz.age"
                capture(config, artifact)
                if inventory(config["essentials"]) != before:
                    raise RuntimeError("Configuration changed during database backup; retry required")
                publish(batch, export, artifact, group)
        for batch in sorted(source.iterdir()):
            if batch.is_dir() and BATCH.fullmatch(batch.name):
                publish(batch, export, group=group)
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        for batch in export.iterdir():
            if batch.is_dir() and not batch.is_symlink() and BATCH.fullmatch(batch.name):
                if dt.datetime.strptime(batch.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc) < cutoff:
                    shutil.rmtree(batch)
        print(json.dumps({"event": "export_complete", "utc": now(), "backfill": backfill}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("/etc/backupdesk/config.json"))
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--wait-ready", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        config = load_config(args.config)
        if args.wait_ready:
            wait_for_sources()
            print(json.dumps({"event": "sources_ready", "utc": now()}))
        else:
            run(config, args.backfill)
    except Exception as error:
        # Do not emit subprocess output, credentials or plaintext archive paths.
        print(json.dumps({"event": "export_failed", "utc": now(), "errorType": type(error).__name__,
                          "message": str(error) if not isinstance(error, subprocess.CalledProcessError) else "Data backup command failed"}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
