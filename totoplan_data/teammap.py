"""Team name matching between the operator and other providers.

norm(): Turkish lower-case, ASCII fold, no punctuation, no club suffixes.
Score per name pair: max(SequenceMatcher ratio, token Jaccard).
Alias hits (from team_map.json) score 1.0.
"""

import json
import re
from difflib import SequenceMatcher

DROP_TOKENS = {"a", "s", "as", "fk", "sk", "jk", "fc", "cf", "ac", "sc", "afc",
               "kulubu", "spor", "futbol", "sportif", "faaliyetler", "ve", "the"}

_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
                       "â": "a", "î": "i", "û": "u", "é": "e", "è": "e", "á": "a",
                       "ñ": "n", "ø": "o", "å": "a", "ä": "a"})


def turkish_lower(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def norm(s):
    s = turkish_lower(s or "").translate(_FOLD)
    s = re.sub(r"[^a-z0-9 ]+", " ", s.replace("&", " and "))
    tokens = s.split()
    kept = [t for t in tokens if t not in DROP_TOKENS]
    if not kept:  # never drop everything
        kept = tokens
    return " ".join(kept)


def _jaccard(a, b):
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


# Words that cut a name short; used for the short display name.
_SUFFIXES = ["Futbol Kulübü", "Spor Kulübü", "Sportif Faaliyetler", "A.Ş.", "AŞ"]


class TeamMap:
    def __init__(self, aliases=None, short=None):
        self.aliases = aliases or {}
        self.short_map = short or {}
        # Equivalence groups: key and its aliases are the same team.
        self._group = {}
        for key, names in self.aliases.items():
            members = {norm(key)} | {norm(n) for n in names}
            existing = {self._group[m] for m in members if m in self._group}
            gid = min(existing) if existing else norm(key)
            for old in existing:  # merge groups
                for k, v in list(self._group.items()):
                    if v == old:
                        self._group[k] = gid
            for m in members:
                self._group[m] = gid

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return cls(d.get("aliases"), d.get("short"))

    def score(self, a, b):
        na, nb = norm(a), norm(b)
        if not na or not nb:
            return 0.0
        if na == nb:
            return 1.0
        ga, gb = self._group.get(na), self._group.get(nb)
        if ga is not None and ga == gb:
            return 1.0
        return max(SequenceMatcher(None, na, nb).ratio(), _jaccard(na, nb))

    def short(self, name):
        if name in self.short_map:
            return self.short_map[name][:20]
        s = name
        for suf in _SUFFIXES:
            s = re.sub(r"\s+" + re.escape(suf) + r"\s*$", "", s, flags=re.I)
        s = s.strip()
        if s and len(s) <= 20:
            return s
        return None

    def pair_score(self, home_a, away_a, home_b, away_b):
        return min(self.score(home_a, home_b), self.score(away_a, away_b))

    def match_events(self, matches, events, window_s=3 * 3600):
        """Pair operator matches with provider events.

        matches: objects with .home .away .kickoff (aware datetime) .ext_id
        events: objects with .home .away .kickoff_utc
        Returns (pairs, log): pairs = {ext_id: (event, score)}; log = lines for
        fuzzy matches below 0.95 so the owner can add aliases.
        """
        cands = []  # (score, mi, ei)
        by_match = {}
        for mi, m in enumerate(matches):
            for ei, e in enumerate(events):
                if e.kickoff_utc is None or m.kickoff is None:
                    continue
                if abs((e.kickoff_utc - m.kickoff).total_seconds()) > window_s:
                    continue
                sc = self.pair_score(m.home, m.away, e.home, e.away)
                cands.append((sc, mi, ei))
                by_match.setdefault(mi, []).append(sc)
        cands.sort(key=lambda c: -c[0])
        pairs, log = {}, []
        used_e = set()
        for sc, mi, ei in cands:
            m = matches[mi]
            if m.ext_id in pairs or ei in used_e:
                continue
            strong_others = [s for s in by_match[mi] if s >= 0.70]
            unique_best = len(strong_others) == 1
            if sc >= 0.80 or (sc >= 0.70 and unique_best):
                pairs[m.ext_id] = (events[ei], sc)
                used_e.add(ei)
                if sc < 0.95:
                    log.append("fuzzy team match %.2f: '%s - %s' ~ '%s - %s'" % (
                        sc, m.home, m.away, events[ei].home, events[ei].away))
        return pairs, log
