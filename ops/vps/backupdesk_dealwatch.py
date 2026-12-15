#!/usr/bin/env python3
"""Stream a private DealWatch recovery bundle to stdout; pipe directly into age."""
import argparse
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tarfile
import time

MAX_DATABASE = 256 * 1024 * 1024
MAX_FILE = 16 * 1024 * 1024


def safe_path(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Symlink in DealWatch recovery source")
    return path


def read_file(path, limit=MAX_FILE):
    safe_path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise ValueError("Unsupported DealWatch recovery file")
        data = source.read(limit + 1)
        after = os.fstat(source.fileno())
    if len(data) != before.st_size or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        raise ValueError("DealWatch recovery file changed during capture")
    return data


def database_snapshot(path):
    path = safe_path(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_DATABASE:
        raise ValueError("Unsupported DealWatch SQLite source")
    deadline = time.monotonic() + 30
    page_size = 4096
    def progress(status, remaining, total):
        if time.monotonic() > deadline or total * page_size > MAX_DATABASE:
            raise TimeoutError("DealWatch SQLite snapshot exceeded its bound")
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as source, \
         closing(sqlite3.connect(':memory:')) as snapshot:
        page_size = source.execute("PRAGMA page_size").fetchone()[0]
        source.backup(snapshot, pages=128, progress=progress, sleep=0.1)
        if snapshot.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError("DealWatch SQLite snapshot failed integrity check")
        data = snapshot.serialize()
    if len(data) > MAX_DATABASE or path.stat().st_ino != info.st_ino:
        raise ValueError("DealWatch SQLite source changed identity or exceeded its bound")
    return data


def add_bytes(archive, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o600
    archive.addfile(info, io.BytesIO(data))


def capture(root, output):
    root = safe_path(root)
    # Explicit files only: no old releases, snapshot duplicates, lock or journal files.
    stable = ['compose.env', 'web-secret-key', 'telegram/worker.env']
    secrets = {name: read_file(root / name) for name in stable}
    sessions = sorted((root / 'telegram').glob('*.session'))
    if not sessions:
        raise ValueError("DealWatch Telegram session is missing")
    metadata = {'schemaVersion': 1, 'files': {}, 'note':
                'Independent SQLite snapshots. Restore with worker stopped; reconcile delivery/checkpoint state and current source permissions before starting one worker.'}
    with tarfile.open(fileobj=output, mode='w|gz') as archive:
        def add(name, data):
            add_bytes(archive, name, data)
            metadata['files'][name] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        add('data/dealwatch.sqlite3', database_snapshot(root / 'data/dealwatch.sqlite3'))
        for session in sessions:
            add('telegram/' + session.name, database_snapshot(session))
        for name, data in secrets.items():
            add(name, data)
        media = safe_path(root / 'media')
        if not media.is_dir():
            raise ValueError("DealWatch private media directory is missing")
        for path in sorted(media.rglob('*')):
            safe_path(path)
            if not path.is_dir():
                add(path.relative_to(root).as_posix(), read_file(path))
        if any(read_file(root / name) != value for name, value in secrets.items()):
            raise ValueError("DealWatch secrets changed during capture")
        add_bytes(archive, 'dealwatch-recovery.json', json.dumps(metadata).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('/home/luan/projects/dealwatch/.local/production'))
    args = parser.parse_args()
    try:
        capture(args.root, sys.stdout.buffer)
    except Exception as error:
        # No exception text: paths/provider errors may carry private details.
        print('DealWatch recovery capture failed: ' + type(error).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
