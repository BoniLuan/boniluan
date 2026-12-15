#!/usr/bin/env python3
"""Validate a DealWatch recovery archive without starting services or sending messages."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import sys
import tarfile
import tempfile


def verify_stream(stream):
    observed = {}
    metadata = None
    databases = 0
    photos = 0
    with tempfile.TemporaryDirectory(prefix='backupdesk-restore-check-') as temporary:
        with tarfile.open(fileobj=stream, mode='r|gz') as archive:
            for member in archive:
                name = member.name
                parts = PurePosixPath(name).parts
                if not member.isfile() or not parts or name.startswith('/') or '..' in parts or name in observed:
                    raise ValueError('Unsafe recovery archive member')
                allowed = name in ('compose.env', 'web-secret-key', 'telegram/worker.env', 'data/dealwatch.sqlite3', 'dealwatch-recovery.json')
                allowed |= name.startswith('telegram/') and len(parts) == 2 and name.endswith('.session')
                allowed |= name.startswith('media/')
                if not allowed or member.size > 256 * 1024 * 1024:
                    raise ValueError('Unexpected or oversized recovery archive member')
                source = archive.extractfile(member)
                if name == 'dealwatch-recovery.json':
                    if metadata is not None or member.size > 4 * 1024 * 1024:
                        raise ValueError('Invalid recovery metadata')
                    metadata = json.load(source)
                    continue
                checksum = hashlib.sha256()
                database = name == 'data/dealwatch.sqlite3' or name.endswith('.session')
                # Materialize databases only, in a private disposable directory.
                target = Path(temporary) / ('database-' + str(databases) + '.sqlite3')
                output = os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') if database else None
                count = 0
                try:
                    while chunk := source.read(128 * 1024):
                        checksum.update(chunk)
                        count += len(chunk)
                        if output: output.write(chunk)
                finally:
                    if output: output.close()
                if count != member.size:
                    raise ValueError('Truncated recovery archive member')
                observed[name] = {'size': count, 'sha256': checksum.hexdigest()}
                if database:
                    with closing(sqlite3.connect(target)) as restored:
                        if restored.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                            raise ValueError('Restored SQLite integrity failed')
                        if restored.execute('PRAGMA foreign_key_check').fetchone() is not None:
                            raise ValueError('Restored SQLite foreign keys failed')
                    databases += 1
                elif name.startswith('media/'):
                    photos += 1
    required = {'data/dealwatch.sqlite3', 'compose.env', 'web-secret-key', 'telegram/worker.env'}
    if not metadata or metadata.get('schemaVersion') != 1 or metadata.get('files') != observed:
        raise ValueError('Recovery metadata does not match captured files')
    if not required.issubset(observed) or not any(name.startswith('telegram/') and name.endswith('.session') for name in observed):
        raise ValueError('Incomplete DealWatch recovery archive')
    return {'sqliteDatabasesRestored': databases, 'integrityAndForeignKeysValid': True,
            'mediaFilesVerified': photos, 'filesVerified': len(observed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--identity', type=Path, required=True)
    parser.add_argument('--age', default='/usr/local/lib/backupdesk/age')
    args = parser.parse_args()
    os.umask(0o077)
    child = None
    try:
        manifest = json.loads((args.archive.parent / 'manifest.json').read_text())
        artifact = next(a for a in manifest['artifacts'] if a['name'] == args.archive.name and a['project'] == 'dealwatch')
        with args.archive.open('rb') as ciphertext:
            if hashlib.file_digest(ciphertext, 'sha256').hexdigest() != artifact['sha256']:
                raise ValueError('Encrypted artifact checksum mismatch')
        child = subprocess.Popen([args.age, '-d', '-i', str(args.identity), str(args.archive)],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        result = verify_stream(child.stdout)
        while child.stdout.read(128 * 1024): pass  # Require the authenticated end of the age stream.
        if child.wait() != 0:
            raise ValueError('Recovery archive decryption failed')
        print(json.dumps({'batchId': manifest['batchId'], **result}))
    except Exception as error:
        if child and child.poll() is None:
            child.kill()
            child.wait()
        print('DealWatch recovery verification failed: ' + type(error).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
