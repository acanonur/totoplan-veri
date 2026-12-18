"""Tiny HTTP layer: GET only, honest User-Agent, timeout, size cap, gzip.

The rest of the code only needs `client.get_json(url)` (and `client.get` when
response headers matter), so tests can pass a fake client that never touches
the network.
"""

import gzip
import json
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter

USER_AGENT = "TotoPlanData/1.0 (+https://github.com/acanonur/totoplan-veri)"
TIMEOUT_S = 15
DEFAULT_MAX_BYTES = 6_000_000  # biggest source is about 2.8 MB (iddaa bulletin)


class HttpError(Exception):
    """A request failed (network, status, size, or bad JSON)."""


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise HttpError("redirect to a non-https URL refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Response:
    def __init__(self, status, headers, data):
        self.status = status
        self.headers = headers  # lower-case keys
        self.data = data  # bytes, already decompressed

    def json(self):
        try:
            return json.loads(self.data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HttpError("response is not valid JSON: %s" % exc) from exc


def _decompress(raw, encoding, max_bytes):
    encoding = (encoding or "").lower()
    if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif encoding == "deflate":
        d = zlib.decompressobj()
    else:
        return raw
    out = d.decompress(raw, max_bytes + 1)
    if len(out) > max_bytes:
        raise HttpError("decompressed response is larger than the size cap")
    return out


class Client:
    """Real client. At most one request per URL per run (cached in memory)."""

    def __init__(self, timeout=TIMEOUT_S, max_bytes=DEFAULT_MAX_BYTES,
                 max_per_host=None, user_agent=USER_AGENT):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_per_host = max_per_host
        self.user_agent = user_agent
        self.requests_by_host = Counter()
        self._cache = {}
        self._opener = urllib.request.build_opener(_HttpsOnlyRedirect())

    def get(self, url, headers=None, max_bytes=None):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https":
            raise HttpError("only https URLs are allowed")
        if url in self._cache:
            return self._cache[url]
        host = parts.netloc
        if self.max_per_host is not None and self.requests_by_host[host] >= self.max_per_host:
            raise HttpError("request budget for %s used up" % host)
        cap = max_bytes or self.max_bytes
        hdrs = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }
        hdrs.update(headers or {})
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        self.requests_by_host[host] += 1
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read(cap + 1)
                if len(raw) > cap:
                    raise HttpError("response is larger than the size cap")
                data = _decompress(raw, resp.headers.get("Content-Encoding"), cap)
                out = Response(resp.status,
                               {k.lower(): v for k, v in resp.headers.items()}, data)
        except urllib.error.HTTPError as exc:
            raise HttpError("HTTP %d from %s" % (exc.code, host)) from exc
        except (urllib.error.URLError, OSError, zlib.error) as exc:
            raise HttpError("network error for %s: %s" % (host, exc)) from exc
        self._cache[url] = out
        return out

    def get_json(self, url, headers=None, max_bytes=None):
        return self.get(url, headers=headers, max_bytes=max_bytes).json()
