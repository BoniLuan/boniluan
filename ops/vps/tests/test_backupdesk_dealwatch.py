from contextlib import closing
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('dealwatch_backup', Path(__file__).parents[1] / 'backupdesk_dealwatch.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
verify_spec = importlib.util.spec_from_file_location('verify_dw', Path(__file__).parents[1] / 'verify-dealwatch-backup.py')
v = importlib.util.module_from_spec(verify_spec)
verify_spec.loader.exec_module(v)


class DealWatchBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for directory in ('data', 'telegram', 'media'):
            (self.root / directory).mkdir(mode=0o700)
        for filename in ('compose.env', 'web-secret-key', 'telegram/worker.env'):
            (self.root / filename).write_bytes(b'synthetic secret')
        for filename in ('data/dealwatch.sqlite3', 'telegram/dealwatch.session'):
            with closing(sqlite3.connect(self.root / filename)) as db, db:
                db.execute('CREATE TABLE state (value TEXT)')
                db.execute("INSERT INTO state VALUES ('preserve me')")
        (self.root / 'media' / 'photo.jpg').write_bytes(b'synthetic photo')

    def test_bundle_restores_both_databases_and_excludes_transient_files(self):
        (self.root / 'telegram' / 'worker.lock').write_text('lock')
        buffer = io.BytesIO()
        p.capture(self.root, buffer)
        with tarfile.open(fileobj=io.BytesIO(buffer.getvalue()), mode='r:gz') as archive:
            names = archive.getnames()
            self.assertNotIn('telegram/worker.lock', names)
            self.assertFalse(any(name.endswith('-journal') for name in names))
            metadata = json.load(archive.extractfile('dealwatch-recovery.json'))
            self.assertIn('media/photo.jpg', metadata['files'])
            for name in ('data/dealwatch.sqlite3', 'telegram/dealwatch.session'):
                with closing(sqlite3.connect(':memory:')) as restored:
                    restored.deserialize(archive.extractfile(name).read())
                    self.assertEqual(restored.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
                    self.assertEqual(restored.execute('SELECT value FROM state').fetchall(), [('preserve me',)])

    def test_recovery_verifier_restores_bundle_and_rejects_changed_photo(self):
        buffer = io.BytesIO()
        p.capture(self.root, buffer)
        result = v.verify_stream(io.BytesIO(buffer.getvalue()))
        self.assertEqual(result['sqliteDatabasesRestored'], 2)
        self.assertEqual(result['mediaFilesVerified'], 1)
        modified = io.BytesIO()
        with tarfile.open(fileobj=io.BytesIO(buffer.getvalue()), mode='r:gz') as original, \
             tarfile.open(fileobj=modified, mode='w:gz') as changed:
            for member in original:
                data = original.extractfile(member).read()
                if member.name == 'media/photo.jpg': data = b'x' * len(data)
                changed.addfile(member, io.BytesIO(data))
        with self.assertRaises(ValueError): v.verify_stream(io.BytesIO(modified.getvalue()))

    def test_encrypted_bundle_cli_and_authenticated_truncation(self):
        import hashlib
        import shutil
        import subprocess
        age = shutil.which('age') or str(Path.home() / '.local/bin/age')
        keygen = shutil.which('age-keygen') or str(Path.home() / '.local/bin/age-keygen')
        if not Path(age).is_file() or not Path(keygen).is_file():
            self.skipTest('age and age-keygen are required for encrypted CLI validation')
        identity = self.root / 'synthetic.age-key'
        subprocess.run([keygen, '-o', str(identity)], check=True, capture_output=True)
        recipient = subprocess.check_output([keygen, '-y', str(identity)], text=True).strip()
        plaintext = io.BytesIO()
        p.capture(self.root, plaintext)
        encrypted = self.root / 'dealwatch.tar.gz.age'
        subprocess.run([age, '-r', recipient, '-o', str(encrypted)], input=plaintext.getvalue(), check=True, capture_output=True)
        def manifest():
            (self.root / 'manifest.json').write_text(json.dumps({'batchId': '20261215T034500Z', 'artifacts': [
                {'name': encrypted.name, 'project': 'dealwatch', 'sha256': hashlib.sha256(encrypted.read_bytes()).hexdigest()}]}))
        manifest()
        command = ['python3', str(Path(__file__).parents[1] / 'verify-dealwatch-backup.py'),
                   '--archive', str(encrypted), '--identity', str(identity), '--age', age]
        result = subprocess.run(command, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['sqliteDatabasesRestored'], 2)
        encrypted.write_bytes(encrypted.read_bytes()[:-12])
        manifest()  # Bypass ciphertext checksum, specifically test age authentication.
        result = subprocess.run(command, capture_output=True, text=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')

    def test_sqlite_wal_commits_are_included_without_checkpoint(self):
        path = self.root / 'data/dealwatch.sqlite3'
        with closing(sqlite3.connect(path)) as source:
            source.execute('PRAGMA journal_mode=WAL')
            source.execute("INSERT INTO state VALUES ('committed WAL')")
            source.commit()
            snapshot = p.database_snapshot(path)
        restored_path = self.root / 'restored.sqlite3'
        restored_path.write_bytes(snapshot)
        with closing(sqlite3.connect(restored_path)) as restored:
            self.assertEqual(restored.execute('SELECT count(*) FROM state').fetchone()[0], 2)

    def test_symlink_media_and_missing_session_fail_closed(self):
        link = self.root / 'media' / 'outside'
        link.symlink_to('/etc/passwd')
        with self.assertRaises(ValueError): p.capture(self.root, io.BytesIO())
        link.unlink()
        (self.root / 'telegram/dealwatch.session').unlink()
        with self.assertRaises(ValueError): p.capture(self.root, io.BytesIO())

    def test_fifo_is_rejected_without_waiting_for_a_writer(self):
        import subprocess
        fifo = self.root / 'media' / 'fifo'
        os.mkfifo(fifo)
        code = "import sys;sys.path.insert(0,sys.argv[1]);import backupdesk_dealwatch as p;p.read_file(sys.argv[2])"
        result = subprocess.run(['python3', '-c', code, str(Path(__file__).parents[1]), str(fifo)],
                                capture_output=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'ValueError', result.stderr)


if __name__ == '__main__':
    unittest.main()
