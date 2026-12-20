"""Offline tests for data-pipeline/dealers: manifest, hashes, schema, build output and signing. Standard library only."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DEALERS = os.path.join(os.path.dirname(HERE), 'dealers')
sys.path.insert(0, DEALERS)
import sign_manifest as sm  # noqa: E402

TEMPLATE = os.path.join(DEALERS, 'manifest.template.json')
MANIFEST = os.path.join(DEALERS, 'manifest.json')
SCRIPT = os.path.join(DEALERS, 'sign_manifest.py')


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def have(tool):
    return shutil.which(tool) is not None


class ManifestTest(unittest.TestCase):
    def test_check_command_passes(self):
        p = subprocess.run([sys.executable, '-I', SCRIPT, 'check'], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_committed_manifest_equals_regenerated(self):
        m = load(MANIFEST)
        regenerated = sm.build_manifest(TEMPLATE, DEALERS, m['generated_at'])
        self.assertEqual(m, regenerated)

    def test_schema(self):
        m = load(MANIFEST)
        self.assertEqual(m['schema'], 1)
        ids = set()
        for d in m['dealers']:
            self.assertRegex(d['id'], r'^[a-z0-9-]{2,20}$')
            self.assertNotIn(d['id'], ids)
            ids.add(d['id'])
            start = urlparse(d['start_url'])
            self.assertEqual(start.scheme, 'https')
            self.assertIn(start.hostname, d['allowed_hosts'])
            self.assertIn(d['mode'], ('fill', 'manual'))
            if d['mode'] == 'fill':
                u = urlparse(d['script_url'])
                self.assertEqual(u.scheme, 'https')
                self.assertIn(u.hostname, d['allowed_hosts'] + ['acanonur.github.io'])
                self.assertRegex(d['script_sha256'], r'^[0-9a-f]{64}$')
            else:
                self.assertNotIn('script_url', d)
                self.assertNotIn('script_sha256', d)
            for h in d['allowed_hosts']:
                self.assertRegex(h, r'^[a-z0-9.-]+$')
            self.assertEqual(d['column_price_try'], 10)
            self.assertLessEqual(d['max_columns'], 2500)

    def test_misli_uses_the_phone_template_with_the_default_user_agent(self):
        # misli-2.js handles the phone template; the page's viewport is device-width, so a wide viewport would not help.
        d = [x for x in load(MANIFEST)['dealers'] if x['id'] == 'misli'][0]
        self.assertEqual(d['user_agent'], 'default')
        self.assertNotIn('viewport_width', d)
        self.assertTrue(d['script_url'].endswith('/misli-2.js'))

    def test_script_files_are_small(self):
        for n in os.listdir(DEALERS):
            if n.endswith('.js'):
                self.assertLess(os.path.getsize(os.path.join(DEALERS, n)), 300 * 1024)


@unittest.skipUnless(have('node'), 'node not installed')
class BuildTest(unittest.TestCase):
    def test_generated_scripts_equal_build_output(self):
        with tempfile.TemporaryDirectory() as t:
            dev = os.path.join(t, 'dev')
            shutil.copytree(os.path.join(DEALERS, 'dev'), dev, ignore=shutil.ignore_patterns('out', 'node_modules'))
            subprocess.run(['node', os.path.join(dev, 'build.mjs')], check=True, capture_output=True)
            for n in sorted(os.listdir(t)):
                if n.endswith('.js'):
                    with open(os.path.join(t, n), 'rb') as a, open(os.path.join(DEALERS, n), 'rb') as b:
                        self.assertEqual(a.read(), b.read(), n + ' differs from dev/build.mjs output')
            self.assertTrue(any(n.endswith('.js') for n in os.listdir(t)))


@unittest.skipUnless(have('openssl'), 'openssl not installed')
class SigningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.key = os.path.join(self.dir, 'key.pem')
        subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', self.key], check=True, capture_output=True)
        self.manifest = os.path.join(self.dir, 'manifest.json')
        self.sig = os.path.join(self.dir, 'manifest.json.sig')

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *args):
        return subprocess.run([sys.executable, '-I', SCRIPT, *args], capture_output=True, text=True)

    def sign(self):
        return self.run_tool('sign', '--key', self.key, '--manifest', self.manifest, '--sig', self.sig, '--generated-at', '2026-12-17T12:00:00Z')

    def verify(self):
        pub = self.run_tool('pubkey', '--key', self.key).stdout.strip()
        return self.run_tool('verify', '--pub-b64', pub, '--manifest', self.manifest, '--sig', self.sig)

    def test_round_trip(self):
        p = self.sign()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        v = self.verify()
        self.assertEqual(v.returncode, 0, v.stdout + v.stderr)

    def test_tampered_manifest_fails(self):
        self.assertEqual(self.sign().returncode, 0)
        with open(self.manifest, 'rb') as f:
            data = f.read()
        with open(self.manifest, 'wb') as f:
            f.write(data.replace(b'"enabled": true', b'"enabled": fals', 1))
        self.assertNotEqual(self.verify().returncode, 0)

    def test_wrong_key_fails(self):
        self.assertEqual(self.sign().returncode, 0)
        other = os.path.join(self.dir, 'other.pem')
        subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', other], check=True, capture_output=True)
        pub = self.run_tool('pubkey', '--key', other).stdout.strip()
        v = self.run_tool('verify', '--pub-b64', pub, '--manifest', self.manifest, '--sig', self.sig)
        self.assertNotEqual(v.returncode, 0)

    def test_key_inside_repo_is_refused(self):
        inside = os.path.join(DEALERS, 'test-key-should-not-exist.pem')
        shutil.copy(self.key, inside)
        try:
            p = self.run_tool('sign', '--key', inside, '--manifest', self.manifest, '--sig', self.sig)
        finally:
            os.remove(inside)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('inside the repository', p.stderr)
        self.assertFalse(os.path.exists(self.sig))


if __name__ == '__main__':
    unittest.main()
