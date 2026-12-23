"""Offline tests for data-pipeline/dealers: manifest, hashes, schema, build output, the saving scripts and signing.
Standard library only; the build test needs node, the mock page test node and playwright."""
import contextlib
import io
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
        # misli-4.js handles the phone template; the page's viewport is device-width, so a wide viewport would not help.
        d = [x for x in load(MANIFEST)['dealers'] if x['id'] == 'misli'][0]
        self.assertEqual(d['user_agent'], 'default')
        self.assertNotIn('viewport_width', d)
        self.assertTrue(d['script_url'].endswith('/misli-4.js'))

    def test_autosave_only_for_nesine_and_misli(self):
        dealers = {d['id']: d for d in load(MANIFEST)['dealers']}
        self.assertEqual({i for i, d in dealers.items() if 'autosave' in d}, {'nesine', 'misli'})
        self.assertEqual(dealers['nesine']['autosave'], {'saved_url': 'https://www.nesine.com/kuponlarim/sportoto-kayitli',
                                                         'max_saved': 50,
                                                         'played_url': 'https://www.nesine.com/kuponlarim/sportoto'})
        # No limit of saved coupons is known for this one: the key is left out.
        self.assertEqual(dealers['misli']['autosave'],
                         {'saved_url': 'https://www.misli.com/spor-toto/kuponlarim?type=spor-toto&status=SAVE',
                          'played_url': 'https://www.misli.com/spor-toto/kuponlarim?type=spor-toto'})
        for i in ('nesine', 'misli'):
            d = dealers[i]
            for key in ('saved_url', 'played_url'):
                u = urlparse(d['autosave'][key])
                self.assertEqual(u.scheme, 'https')
                self.assertIn(u.netloc, d['allowed_hosts'])
            self.assertEqual(d['mode'], 'fill')
        self.assertTrue(dealers['nesine']['script_url'].endswith('/nesine-3.js'))

    def test_bad_autosave_is_refused_by_the_tool(self):
        good = {'id': 'x', 'mode': 'fill', 'allowed_hosts': ['www.example.com']}
        sm.check_autosave(good)
        sm.check_autosave(dict(good, autosave={'saved_url': 'https://www.example.com/saved'}))
        saved = {'saved_url': 'https://www.example.com/saved'}
        for more in ({'max_saved': 1}, {'max_saved': 1000}, {'played_url': 'https://www.example.com/played?type=x'}):
            sm.check_autosave(dict(good, autosave=dict(saved, **more)))
        for more in ({'max_saved': 0}, {'max_saved': 1001}, {'max_saved': '50'}, {'max_saved': 50.0}, {'max_saved': True},
                     {'max_saved': None}, {'played_url': 'http://www.example.com/played'},
                     {'played_url': 'https://other.example.com/played'}, {'played_url': ''}, {'played_url': None}):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit, msg=more):
                sm.check_autosave(dict(good, autosave=dict(saved, **more)))
        for bad in (dict(good, autosave={'saved_url': 'http://www.example.com/saved'}),
                    dict(good, autosave={'saved_url': 'https://other.example.com/saved'}),
                    dict(good, autosave={}),
                    dict(good, autosave=None),
                    dict(good, mode='manual', autosave={'saved_url': 'https://www.example.com/saved'})):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                sm.check_autosave(bad)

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


class SavingScriptTest(unittest.TestCase):
    """Static rules for the two scripts that save coupons."""

    # The only functions that may click: the guarded helper of the saving, and the sign boxes and tabs of fill().
    CLICKERS = {
        'nesine-3.js': {'safeClick', 'clearAll', 'setBlock'},
        'misli-4.js': {'safeClick', 'clearAll', 'setBlockDesktop', 'gotoTab', 'applyPhone'},
    }
    # The versions before, which installed apps still load, and how often each new one may click: no more than they did.
    BEFORE = {'nesine-3.js': 'nesine-2.js', 'misli-4.js': 'misli-3.js'}
    KEPT = {
        'nesine-2.js': 'e9c335866a18375c859b5ad55ecedb487aaab7e83eec2855d44964d786a92459',
        'misli-3.js': '741b3cab43942506a05c1688897ecd2bb4d4948c9d7c62a19c4ca7409f86a655',
    }

    def text(self, name):
        with open(os.path.join(DEALERS, name), encoding='utf-8') as f:
            return f.read()

    def test_clicks_only_in_the_listed_helpers(self):
        for name, allowed in self.CLICKERS.items():
            function, found = None, set()
            for line in self.text(name).split('\n'):
                m = re.match(r'  function (\w+)\(', line)
                if m:
                    function = m.group(1)
                elif re.match(r'  var (ADAPTER|AUTOSAVE)\b', line):
                    function = None
                if '.click(' in line and not line.strip().startswith('//'):
                    self.assertIn(function, allowed, '%s: %s' % (name, line.strip()))
                    found.add(function)
            self.assertEqual(found, allowed, name)

    def test_saving_code_never_clicks_by_itself(self):
        # Everything added for the saving goes through safeClick: its one el.click() is the only click there.
        for name in self.CLICKERS:
            text = self.text(name)
            shared = text[text.index('// ---- automatic saving (only'):text.index('// ---- end automatic saving ----')]
            own = text[text.index(': automatic saving ----'):]
            self.assertEqual(shared.count('.click('), 1, name)
            self.assertNotIn('.click(', own, name)
            self.assertNotIn('MouseEvent', text, name)

    def test_no_click_was_added(self):
        for name, before in self.BEFORE.items():
            self.assertEqual(self.text(name).count('.click('), self.text(before).count('.click('), name)

    def test_earlier_versions_stay_as_they_were(self):
        for name, sha in self.KEPT.items():
            self.assertEqual(sm.sha256_file(os.path.join(DEALERS, name)), sha, name)

    def test_header_says_what_the_script_does(self):
        for name in self.CLICKERS:
            header = self.text(name).split('*/')[0]
            self.assertIn('Version %s. GENERATED' % name.split('-')[1].split('.')[0], header)
            self.assertIn('watch() and diag()', header)
            self.assertIn("the coupon the user then confirms is played", header)

    def test_watching_only_reads(self):
        # Watching the user's own play, in the shared part and in the dealer's: no click and no request.
        for name, start, end in (('nesine-3.js', 'function playOutcome(', 'function viewState('),
                                 ('misli-4.js', 'function notePlay(', 'function hookAnswers('),
                                 ('misli-4.js', 'function resultPart(', 'function couponMismatch('),
                                 ('nesine-3.js', "// ---- the user's own play ----", "// ---- end of the user's own play ----"),
                                 ('misli-4.js', "// ---- the user's own play ----", "// ---- end of the user's own play ----")):
            text = self.text(name)
            at = text.index(start)
            part = text[at:text.index(end, at)]
            for word in ('click', '.tap(', 'fetch(', 'getJson', 'XMLHttpRequest', '.post(', '$post', 'location.assign',
                         'location.href', 'sessionStorage', 'dispatchEvent'):
                self.assertNotIn(word, part, '%s %s: %s' % (name, start, word))

    def test_nothing_forbidden(self):
        for name in self.CLICKERS:
            text = self.text(name)
            for word in ('.submit(', 'document.cookie', 'password', 'localStorage', '.purchase', 'addJavascriptInterface',
                         'webkit.messageHandlers'):
                self.assertNotIn(word, text, '%s: %s' % (name, word))
            self.assertIn('window.__totoplan = withAutosave(makeApi(ADAPTER, VERSION, DEALER), AUTOSAVE);', text)
            self.assertIn('if (window.__totoplan && window.__totoplan.dealer === DEALER && window.__totoplan.version >= VERSION) return;', text)

    def test_other_scripts_have_no_saving(self):
        for n in ('bilyoner-1.js', 'iddaa-1.js', 'birebin-1.js', 'misli-1.js', 'misli-2.js', 'nesine-1.js'):
            self.assertNotIn('withAutosave', self.text(n), n)

    @unittest.skipUnless(have_playwright(), 'node or playwright not installed')
    def test_mock_pages(self):
        p = subprocess.run(['node', os.path.join(DEALERS, 'dev', 'autosave-mock.mjs')], capture_output=True, text=True, timeout=400)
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
