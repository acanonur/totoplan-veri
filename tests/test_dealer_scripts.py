"""Offline tests for data-pipeline/dealers: manifest, hashes, schema, build output, the watching scripts and signing.
Standard library only; the build test needs node, the mock page test node and playwright."""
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
        # The script handles the phone template; the page's viewport is device-width, so a wide viewport would not help.
        d = [x for x in load(MANIFEST)['dealers'] if x['id'] == 'misli'][0]
        self.assertEqual(d['user_agent'], 'default')
        self.assertNotIn('viewport_width', d)

    def test_current_scripts(self):
        # Every dealer with a script is filled the same way: no entry says anything about saving coupons.
        dealers = load(MANIFEST)['dealers']
        self.assertEqual({d['id']: os.path.basename(d['script_url']) for d in dealers if d['mode'] == 'fill'},
                         {'nesine': 'nesine-4.js', 'bilyoner': 'bilyoner-1.js', 'misli': 'misli-5.js', 'iddaa': 'iddaa-2.js',
                          'birebin': 'birebin-1.js'})
        self.assertEqual([d['id'] for d in dealers if 'autosave' in d], [])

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


def have_playwright():
    if not have('node'):
        return False
    code = "try { require('playwright'); } catch { require('/opt/node22/lib/node_modules/playwright'); }"
    return subprocess.run(['node', '-e', code], capture_output=True, cwd=HERE).returncode == 0


class WatchingScriptTest(unittest.TestCase):
    """Static rules for the scripts that tell when the user has played the filled coupon."""

    # The only functions that may click: the sign boxes and tabs of fill().
    CLICKERS = {
        'nesine-4.js': {'clearAll', 'setBlock'},
        'misli-5.js': {'clearAll', 'setBlockDesktop', 'gotoTab', 'applyPhone'},
        'iddaa-2.js': {'applyDesktop', 'applyPhone', 'gotoPhoneTab'},
    }
    # The version that brought the fill code of today.
    BEFORE = {'nesine-4.js': 'nesine-1.js', 'misli-5.js': 'misli-2.js', 'iddaa-2.js': 'iddaa-1.js'}
    # Earlier versions: a published file name never gets other content.
    KEPT = {
        'nesine-1.js': 'f9bc7d906d80bb69f60467b40fefb7103e1e284134738f05edbf9e0ec975eb73',
        'misli-1.js': 'ffa1f05a01e2f194a0781239002769879de7ca924d8030dd0e4b1f43a165a3d5',
        'misli-2.js': '6287ed7b9e054bae0f8bc96b7b6a47c1d2b475cc47e0f7bc078efc2152142af9',
        'iddaa-1.js': 'cd098ec56e83d527ce411e94672b5a91b3e2409531febf513ecce3c507c627c0',
    }

    def text(self, name):
        with open(os.path.join(DEALERS, name), encoding='utf-8') as f:
            return f.read()

    def parts(self, name):
        """The shared helpers, the shared watching, the dealer's fill part and its watching part of a watching script."""
        text = self.text(name)
        watching, end = "// ---- the user's own play (only", "// ---- end of the user's own play ----"
        at, after = text.index(watching), text.index(end)
        own = text.index(": the user's own play ----", after)
        return text[:at], text[at:after], text[after + len(end):own], text[own:]

    def test_clicks_only_in_the_listed_helpers(self):
        for name, allowed in self.CLICKERS.items():
            function, found = None, set()
            for line in self.text(name).split('\n'):
                m = re.match(r'  function (\w+)\(', line)
                if m:
                    function = m.group(1)
                elif re.match(r'  var (ADAPTER|PLAY)\b', line):
                    function = None
                if '.click(' in line and not line.strip().startswith('//'):
                    self.assertIn(function, allowed, '%s: %s' % (name, line.strip()))
                    found.add(function)
            self.assertEqual(found, allowed, name)

    def test_filling_is_as_it_was(self):
        # The shared helpers (after the header and the version) and the dealer's own fill part, word for word.
        for name, before in self.BEFORE.items():
            old = self.text(before)
            helpers, _, fill, _ = self.parts(name)
            helpers = helpers[helpers.index('// ---- shared helpers'):].strip()
            fill = fill[:fill.rindex('\n')].strip()
            self.assertIn('function makeApi(', helpers)
            self.assertIn('var ADAPTER = {', fill)
            self.assertIn(helpers, old, name)
            self.assertIn(fill, old, name)

    def test_earlier_versions_stay_as_they_were(self):
        for name, sha in self.KEPT.items():
            self.assertEqual(sm.sha256_file(os.path.join(DEALERS, name)), sha, name)

    def test_header_says_what_the_script_does(self):
        for name in self.CLICKERS:
            header = self.text(name).split('*/')[0]
            self.assertIn('Version %s. GENERATED' % name.split('-')[1].split('.')[0], header)
            self.assertIn('fill(coupon), play }', header)
            self.assertIn('They click nothing and send nothing.', header)

    def test_watching_only_reads(self):
        # No click, no request, no storage, and the page's own events go on as they are.
        for name in self.CLICKERS:
            _, shared, _, own = self.parts(name)
            for part in (shared, own):
                for word in ('.click(', '.tap(', '.submit(', 'dispatchEvent', 'MouseEvent', 'preventDefault', 'stopPropagation',
                             'stopImmediatePropagation', 'fetch(', 'getJson', 'XMLHttpRequest', '.post(', '$post', 'sendBeacon',
                             'location.assign', 'location.replace', 'location.href', 'history.', 'Storage', 'setSelectValue',
                             'setInputValue', '.value ='):
                    self.assertNotIn(word, part, '%s: %s' % (name, word))

    def test_nothing_forbidden(self):
        for name in self.CLICKERS:
            text = self.text(name).split('*/', 1)[1]
            for word in ('.submit(', 'document.cookie', 'password', 'localStorage', '.purchase', 'addJavascriptInterface',
                         'webkit.messageHandlers', 'autosave', 'Autosave'):
                self.assertNotIn(word, text, '%s: %s' % (name, word))
            self.assertIn('window.__totoplan = withPlay(makeApi(ADAPTER, VERSION, DEALER), PLAY);', text)
            self.assertIn('if (window.__totoplan && window.__totoplan.dealer === DEALER && window.__totoplan.version >= VERSION) return;', text)

    def test_the_other_scripts_do_not_watch(self):
        for n in ('bilyoner-1.js', 'birebin-1.js'):
            self.assertNotIn('withPlay', self.text(n), n)

    def test_no_script_saves_coupons(self):
        for n in os.listdir(DEALERS):
            if n.endswith('.js'):
                self.assertNotIn('autosave', self.text(n).lower(), n)

    @unittest.skipUnless(have_playwright(), 'node or playwright not installed')
    def test_mock_pages(self):
        p = subprocess.run(['node', os.path.join(DEALERS, 'dev', 'play-mock.mjs')], capture_output=True, text=True, timeout=400)
        self.assertEqual(p.returncode, 0, p.stdout[-4000:] + p.stderr[-4000:])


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
