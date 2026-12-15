import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import io
import os
import tarfile
from unittest.mock import patch
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('publisher', Path(__file__).parents[1] / 'backupdesk_server.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / p.dt.datetime.now(p.dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        self.source.mkdir()
        self.export = self.root / 'export'
        for name in p.DATA:
            (self.source / name).write_bytes(b'synthetic encrypted fixture ' + name.encode())
        self.checksums()

    def checksums(self):
        (self.source / 'SHA256SUMS').write_text(''.join(p.digest(self.source / n) + '  ' + n + '\n' for n in p.DATA))

    def test_legacy_and_idempotence(self):
        final = p.publish(self.source, self.export)
        manifest = json.loads((final / 'manifest.json').read_text())
        self.assertEqual(manifest['coverage'], 'legacy-data-only')
        self.assertEqual(len(manifest['artifacts']), 6)
        self.assertEqual(p.publish(self.source, self.export), final)

    def test_essentials(self):
        essentials = self.root / 'essentials.age'
        essentials.write_bytes(b'encrypted configuration')
        final = p.publish(self.source, self.export, essentials)
        self.assertEqual(json.loads((final / 'manifest.json').read_text())['coverage'], 'data-and-essentials')

    def test_corrupt_source_does_not_publish(self):
        (self.source / next(iter(p.DATA))).write_bytes(b'corrupt')
        with self.assertRaises(ValueError): p.publish(self.source, self.export)
        self.assertFalse((self.export / self.source.name).exists())

    def test_reject_symlink(self):
        name = next(iter(p.DATA))
        (self.source / name).unlink()
        (self.source / name).symlink_to('/etc/passwd')
        with self.assertRaises(ValueError): p.publish(self.source, self.export)

    def test_changed_source_cannot_overwrite_export(self):
        final = p.publish(self.source, self.export)
        (self.source / next(iter(p.DATA))).write_bytes(b'changed')
        self.checksums()
        with self.assertRaises(ValueError): p.publish(self.source, self.export)
        self.assertTrue(final.exists())

    def test_partial_cleanup_on_copy_failure(self):
        from unittest.mock import patch
        with patch.object(p.shutil, 'copyfile', side_effect=OSError('injected write failure')):
            with self.assertRaises(OSError): p.publish(self.source, self.export)
        self.assertEqual(list(self.export.iterdir()), [])

    def test_configuration_change_prevents_publication(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        config = {'export': str(self.export), 'source': str(self.root), 'group': None,
                  'lock': str(self.root / 'job.lock'), 'work': str(self.root),
                  'backupUser': 'synthetic', 'dataScript': '/synthetic/script', 'essentials': []}
        def fake_capture(_, target): target.write_bytes(b'synthetic encrypted essentials')
        with patch.object(p, 'inventory', side_effect=[{'key': 'before'}, {'key': 'after'}]), \
             patch.object(p.subprocess, 'run', return_value=SimpleNamespace(stdout='Encrypted application backup: '+str(self.source)+'\n')), \
             patch.object(p, 'capture', side_effect=fake_capture):
            with self.assertRaises(RuntimeError): p.run(config)
        self.assertFalse((self.export / self.source.name).exists())

    def test_private_age_identity_is_never_archived(self):
        identity = self.root / 'backup.age-key'
        identity.write_text('synthetic identity fixture')
        with self.assertRaises(ValueError):
            p.capture({'essentials': [str(identity)]}, self.root / 'must-not-exist.age')
        self.assertFalse((self.root / 'must-not-exist.age').exists())

    def test_external_symlink_source_is_rejected_before_encryption(self):
        target = self.root / 'actual.env'; target.write_text('synthetic=value')
        link = self.root / 'app.env'; link.symlink_to(target)
        with patch.object(p.subprocess, 'Popen') as child:
            with self.assertRaises(ValueError): p.capture({'essentials': [str(link)]}, self.root / 'output.age')
            child.assert_not_called()

    def test_nested_external_symlink_is_rejected(self):
        tree = self.root / 'config'; tree.mkdir()
        target = self.root / 'secret'; target.write_text('synthetic secret')
        (tree / 'secret-link').symlink_to(target)
        with self.assertRaises(ValueError): p.inventory([str(tree)])

    def test_internal_certificate_links_have_archived_targets(self):
        tree = self.root / 'certificates'; tree.mkdir()
        (tree / 'archive').mkdir(); target = tree / 'archive' / 'certificate.pem'; target.write_text('synthetic certificate')
        (tree / 'current.pem').symlink_to('archive/certificate.pem')
        files = p.inventory([str(tree)])
        self.assertIn(str(target), files)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w') as archive: archive.add(tree, arcname='certificates')
        with tarfile.open(fileobj=io.BytesIO(buffer.getvalue()), mode='r') as archive:
            self.assertEqual(archive.extractfile('certificates/archive/certificate.pem').read(), b'synthetic certificate')
            self.assertTrue(archive.getmember('certificates/current.pem').issym())

    def test_live_receipt_during_dump_does_not_abort_publication(self):
        stable = self.root / 'app.env'; stable.write_text('stable configuration')
        receipts = self.root / 'receipts.json'; receipts.write_text('{"count":1}')
        config = {'export': str(self.export), 'source': str(self.root), 'group': None,
                  'lock': str(self.root / 'job.lock'), 'work': str(self.root), 'backupUser': 'synthetic',
                  'dataScript': '/synthetic/script', 'essentials': [str(stable)], 'mutable': [str(receipts)]}
        captured = []
        def job(*args, **kwargs):
            replacement = self.root / 'replacement'; replacement.write_text('{"count":2}'); replacement.replace(receipts)
            return SimpleNamespace(stdout='Encrypted application backup: '+str(self.source)+'\n')
        def capture(config, output):
            memory = io.BytesIO()
            with tarfile.open(fileobj=memory, mode='w') as archive: p.add_mutable(archive, config['mutable'])
            with tarfile.open(fileobj=io.BytesIO(memory.getvalue()), mode='r') as archive:
                captured.append(archive.extractfile(str(receipts).lstrip('/')).read())
            output.write_bytes(b'synthetic ciphertext')
        with patch.object(p.subprocess, 'run', side_effect=job), patch.object(p, 'capture', side_effect=capture): p.run(config)
        self.assertEqual(captured, [b'{"count":2}'])
        self.assertTrue((self.export / self.source.name / 'essentials.tar.gz.age').exists())

    def test_atomic_replacement_during_mutable_read_keeps_old_inode(self):
        receipts = self.root / 'receipts.json'; receipts.write_bytes(b'old complete snapshot')
        original = p.os.fdopen
        class Reader:
            def __init__(self, source): self.source = source
            def __enter__(self): return self
            def __exit__(self, *args): self.source.close()
            def fileno(self): return self.source.fileno()
            def read(self, count):
                replacement = receipts.parent / 'new-receipts'; replacement.write_bytes(b'new complete snapshot'); replacement.replace(receipts)
                return self.source.read(count)
        with patch.object(p.os, 'fdopen', side_effect=lambda *args, **kwargs: Reader(original(*args, **kwargs))):
            content, _ = p.mutable_snapshot(receipts)
        self.assertEqual(content, b'old complete snapshot')
        self.assertEqual(receipts.read_bytes(), b'new complete snapshot')

    def test_mutable_identity_and_symlinks_are_rejected(self):
        identity = self.root / 'backup.age-key'; identity.write_text('synthetic private identity')
        with self.assertRaises(ValueError): p.mutable_snapshot(identity)
        link = self.root / 'alias'; link.symlink_to(identity)
        with self.assertRaises(ValueError): p.mutable_snapshot(link)

    def test_live_state_cannot_overlap_guarded_configuration(self):
        receipts = self.root / 'receipts.json'; receipts.write_text('{}')
        with self.assertRaises(ValueError):
            p.validate_layout({'essentials': [str(self.root)], 'mutable': [str(receipts)]})

    def test_readiness_waits_through_startup_and_finishes(self):
        tick = [0]; states = iter([False, False, True])
        def sleep(seconds): tick[0] += seconds
        p.wait_for_sources(timeout=20, interval=5, check=lambda: next(states), clock=lambda: tick[0], sleep=sleep)
        self.assertEqual(tick[0], 10)

    def test_readiness_failure_is_bounded_and_retry_can_succeed(self):
        tick = [0]
        def sleep(seconds): tick[0] += seconds
        with self.assertRaises(RuntimeError):
            p.wait_for_sources(timeout=12, interval=5, check=lambda: False, clock=lambda: tick[0], sleep=sleep)
        self.assertEqual(tick[0], 12)
        p.wait_for_sources(check=lambda: True)

    def test_running_but_unhealthy_database_is_not_ready(self):
        containers = [{'State': {'Running': True, 'Health': {'Status': 'healthy'}}} for _ in p.SOURCES]
        containers[0]['State']['Health']['Status'] = 'starting'
        with patch.object(p.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(containers))):
            self.assertFalse(p.sources_ready())


    def test_fifo_mutable_source_is_rejected_without_blocking(self):
        import subprocess
        fifo = self.root / 'fifo'
        os.mkfifo(fifo)
        code = "import sys;sys.path.insert(0,sys.argv[1]);import backupdesk_server as p;p.mutable_snapshot(sys.argv[2])"
        result = subprocess.run(['python3', '-c', code, str(Path(__file__).parents[1]), str(fifo)],
                                capture_output=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'ValueError', result.stderr)

    def test_optional_dealwatch_artifact_and_legacy_batches_coexist(self):
        name = 'dealwatch.tar.gz.age'
        (self.source / name).write_bytes(b'synthetic encrypted DealWatch')
        with (self.source / 'SHA256SUMS').open('a') as stream:
            stream.write(p.digest(self.source / name) + '  ' + name + '\n')
        final = p.publish(self.source, self.export)
        manifest = json.loads((final / 'manifest.json').read_text())
        self.assertEqual(len(manifest['artifacts']), 7)
        self.assertEqual(next(a['project'] for a in manifest['artifacts'] if a['name'] == name), 'dealwatch')
        self.assertEqual(p.publish(self.source, self.export), final)


if __name__ == '__main__': unittest.main()
