#!/usr/bin/env python3
"""Root-only public-key enrollment and non-secret connection profile export."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile


def authorize(path):
    text = path.read_text().strip()
    if '\n' in text or not re.fullmatch(r'ssh-rsa [A-Za-z0-9+/]+={0,2}(?: [a-zA-Z0-9@._-]+)?', text):
        raise ValueError('Expected one RSA public key, without SSH options')
    blob = base64.b64decode(text.split()[1], validate=True)
    offset = 0
    fields = []
    for _ in range(3):
        length = struct.unpack_from('>I', blob, offset)[0]
        offset += 4
        fields.append(blob[offset:offset + length])
        offset += length
    if offset != len(blob) or fields[0] != b'ssh-rsa' or int.from_bytes(fields[2], 'big').bit_length() < 3072:
        raise ValueError('RSA key must contain at least 3072 bits')
    canonical = 'restrict ssh-rsa ' + text.split()[1] + ' backupdesk-client\n'
    target = Path('/etc/ssh/authorized_keys/vps-backup-reader')
    existing = target.read_text() if target.exists() else ''
    if text.split()[1] not in existing.split():
        with tempfile.NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as f:
            f.write(existing + canonical)
            temp = Path(f.name)
        # Public keys must be readable when sshd opens this file as the target user.
        os.chmod(temp, 0o644)
        os.replace(temp, target)
    print('Public key enrolled. No SSH reload is necessary.')


def profile(host):
    if not host or any(c.isspace() for c in host):
        raise ValueError('Invalid host')
    pub = Path('/etc/ssh/ssh_host_ed25519_key.pub').read_text().split()[1]
    fingerprint = 'SHA256:' + base64.b64encode(hashlib.sha256(base64.b64decode(pub)).digest()).decode().rstrip('=')
    print(json.dumps({'schemaVersion': 1, 'host': host, 'port': 2277, 'username': 'vps-backup-reader',
                      'remotePath': '/backups', 'hostKeySha256': fingerprint}, indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('authorize').add_argument('public_key_file', type=Path)
    sub.add_parser('profile').add_argument('--host', required=True)
    args = p.parse_args()
    if os.geteuid() != 0:
        p.error('Run as root')
    if args.command == 'authorize':
        authorize(args.public_key_file)
    else:
        profile(args.host)
