#!/usr/bin/env python3
"""Fill, sign and verify the dealer manifest. Python 3 standard library plus the openssl command line tool.

Commands (run from anywhere; paths default to this folder):

  sign_manifest.py fill                         write manifest.json with the script sha256 values (unsigned; for the app bundles)
  sign_manifest.py check                        check that manifest.json matches the scripts on disk (no key needed)
  sign_manifest.py sign   --key PRIVATE.pem     fill + write manifest.json.sig (DER ECDSA P-256 / SHA-256 over the exact bytes of manifest.json)
  sign_manifest.py verify --pub PUBLIC.pem      verify manifest.json.sig (and the script hashes). Also: --pub-b64 BASE64_SPKI
  sign_manifest.py pubkey --key PRIVATE.pem     print the base64 SubjectPublicKeyInfo of the key (the value that goes into the apps)

This tool never creates or stores a key. The private key stays outside the repository; sign refuses a key path inside it.
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))


def die(msg):
    print('error: ' + msg, file=sys.stderr)
    sys.exit(1)


def openssl(*args, input_bytes=None):
    try:
        p = subprocess.run(['openssl', *args], input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        die('the openssl command line tool was not found')
    if p.returncode != 0:
        msg = (p.stderr + p.stdout).decode('utf-8', 'replace').strip()
        die('openssl %s failed: %s' % (args[0], msg))
    return p.stdout


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def repo_root(start):
    d = os.path.abspath(start)
    while True:
        if os.path.exists(os.path.join(d, '.git')):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def script_path(dealer, folder):
    name = os.path.basename(urlparse(dealer['script_url']).path)
    if not name.endswith('.js') or '/' in name or name.startswith('.'):
        die('bad script_url for %s' % dealer.get('id'))
    return os.path.join(folder, name)


def check_autosave(d):
    """'autosave' is optional: only for a fill dealer, with an https saved_url on one of its allowed hosts. Optional in it:
    max_saved (1..1000, how many coupons the dealer keeps saved) and played_url (like saved_url)."""
    if 'autosave' not in d:
        return
    a = d['autosave']

    def allowed(url):
        u = urlparse(str(url))
        return u.scheme == 'https' and u.netloc in d['allowed_hosts']

    if d['mode'] != 'fill' or not isinstance(a, dict) or not allowed(a.get('saved_url', '')):
        die('bad autosave for ' + d['id'])
    if 'max_saved' in a and not (type(a['max_saved']) is int and 1 <= a['max_saved'] <= 1000):
        die('bad max_saved for ' + d['id'])
    if 'played_url' in a and not allowed(a['played_url']):
        die('bad played_url for ' + d['id'])


def build_manifest(template_path, folder, generated_at):
    with open(template_path, 'r', encoding='utf-8') as f:
        m = json.load(f)
    if m.get('schema') != 1:
        die('template schema must be 1')
    if generated_at:
        m['generated_at'] = generated_at
    ids = set()
    for d in m['dealers']:
        if d['id'] in ids:
            die('duplicate dealer id ' + d['id'])
        ids.add(d['id'])
        if d['mode'] == 'fill':
            p = script_path(d, folder)
            if not os.path.isfile(p):
                die('script not found: ' + p)
            d['script_sha256'] = sha256_file(p)
        elif d['mode'] == 'manual':
            d.pop('script_url', None)
            d.pop('script_sha256', None)
        else:
            die('bad mode for ' + d['id'])
        check_autosave(d)
    return m


def write_manifest(m, out_path):
    data = (json.dumps(m, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
    if len(data) > 256 * 1024:
        die('manifest is larger than the 256 KB cap of the apps')
    with open(out_path, 'wb') as f:
        f.write(data)
    return data


def check_hashes(manifest_path, folder):
    with open(manifest_path, 'r', encoding='utf-8') as f:
        m = json.load(f)
    bad = 0
    for d in m['dealers']:
        if d['mode'] != 'fill':
            continue
        p = script_path(d, folder)
        if not os.path.isfile(p):
            print('MISSING  %s' % p)
            bad += 1
            continue
        h = sha256_file(p)
        if h != d.get('script_sha256'):
            print('MISMATCH %s manifest=%s file=%s' % (d['id'], d.get('script_sha256'), h))
            bad += 1
        else:
            print('ok       %s %s' % (d['id'], h))
    return bad == 0


def cmd_fill(a):
    m = build_manifest(a.template, a.dir, a.generated_at)
    write_manifest(m, a.manifest)
    print('wrote', a.manifest)


def cmd_check(a):
    sys.exit(0 if check_hashes(a.manifest, a.dir) else 1)


def cmd_sign(a):
    key = os.path.realpath(a.key)
    if not os.path.isfile(key):
        die('key file not found')
    root = repo_root(HERE)
    if root and os.path.commonpath([root, key]) == root:
        die('the private key is inside the repository (%s). Keep it outside, for example in ~/keys.' % root)
    text = openssl('pkey', '-in', key, '-noout', '-text').decode()
    if 'prime256v1' not in text and 'P-256' not in text:
        die('the key is not an EC P-256 key (use: openssl ecparam -name prime256v1 -genkey -noout -out key.pem)')
    now = a.generated_at or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    m = build_manifest(a.template, a.dir, now)
    write_manifest(m, a.manifest)
    openssl('dgst', '-sha256', '-sign', key, '-out', a.sig, a.manifest)
    print('wrote', a.manifest)
    print('wrote', a.sig)
    # Self-check with the public half, so a wrong key file is noticed at once.
    pub = openssl('pkey', '-in', key, '-pubout')
    with tempfile.TemporaryDirectory() as t:
        pp = os.path.join(t, 'pub.pem')
        with open(pp, 'wb') as f:
            f.write(pub)
        openssl('dgst', '-sha256', '-verify', pp, '-signature', a.sig, a.manifest)
    print('signature verified with the matching public key')


def pub_pem_from_b64(b64):
    der = base64.b64decode(b64)
    pem = b'-----BEGIN PUBLIC KEY-----\n' + base64.encodebytes(der) + b'-----END PUBLIC KEY-----\n'
    return pem


def cmd_verify(a):
    with tempfile.TemporaryDirectory() as t:
        if a.pub_b64:
            pp = os.path.join(t, 'pub.pem')
            with open(pp, 'wb') as f:
                f.write(pub_pem_from_b64(a.pub_b64.strip()))
        elif a.pub:
            pp = a.pub
        else:
            die('give --pub PUBLIC.pem or --pub-b64')
        out = openssl('dgst', '-sha256', '-verify', pp, '-signature', a.sig, a.manifest)
        print(out.decode().strip())
    sys.exit(0 if check_hashes(a.manifest, a.dir) else 1)


def cmd_pubkey(a):
    der = openssl('pkey', '-in', a.key, '-pubout', '-outform', 'DER')
    print(base64.b64encode(der).decode('ascii'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    def common(p):
        p.add_argument('--dir', default=HERE, help='folder with the *.js scripts (default: this folder)')
        p.add_argument('--template', default=os.path.join(HERE, 'manifest.template.json'))
        p.add_argument('--manifest', default=os.path.join(HERE, 'manifest.json'))
        p.add_argument('--sig', default=os.path.join(HERE, 'manifest.json.sig'))
        p.add_argument('--generated-at', default=None, help='fixed generated_at value (default: template for fill, now for sign)')

    p = sub.add_parser('fill'); common(p); p.set_defaults(fn=cmd_fill)
    p = sub.add_parser('check'); common(p); p.set_defaults(fn=cmd_check)
    p = sub.add_parser('sign'); common(p); p.add_argument('--key', required=True); p.set_defaults(fn=cmd_sign)
    p = sub.add_parser('verify'); common(p); p.add_argument('--pub'); p.add_argument('--pub-b64'); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser('pubkey'); p.add_argument('--key', required=True); p.set_defaults(fn=cmd_pubkey)
    a = ap.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()
