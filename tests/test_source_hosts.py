import os
import re
import unittest
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "totoplan_data")

# Nesine's robots.txt (https://www.nesine.com/robots.txt, lines 49-79, `User-agent: *`)
# disallows its API hosts. Our rule: never read a robots-disallowed host or path.
# st.nesine.com (dealers.py, play percentages) is not on that disallow list.
DENIED_HOSTS = {
    "bulten.nesine.com",
    "api.nesine.com",
    "apils.nesine.com",
    "istatistik.nesine.com",
}


class SourceHostRuleTest(unittest.TestCase):
    def test_no_source_url_points_at_a_robots_disallowed_host(self):
        found = 0
        for dirpath, _, files in os.walk(PKG):
            for name in files:
                if not name.endswith(".py"):
                    continue
                with open(os.path.join(dirpath, name), encoding="utf-8") as f:
                    text = f.read()
                for url in re.findall(r"https?://[^\s\"'<>)]+", text):
                    found += 1
                    host = (urlparse(url).hostname or "").lower()
                    self.assertNotIn(host, DENIED_HOSTS, "%s: %s" % (name, url))
        self.assertGreater(found, 0)    # the scan really looked at something

    def test_deny_list_is_not_silently_emptied(self):
        self.assertIn("bulten.nesine.com", DENIED_HOSTS)


if __name__ == "__main__":
    unittest.main()
