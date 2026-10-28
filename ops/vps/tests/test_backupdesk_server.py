import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('publisher', Path(__file__).parents[1] / 'backupdesk_server.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / '20261028T034500Z'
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


if __name__ == '__main__': unittest.main()
