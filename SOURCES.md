# Sources

Checked on 17 Dec 2026 from a US IP. All requests are plain `GET`, no login, no
cookie, no key. These are public but **undocumented** endpoints. They can change
without notice. No terms of use were found that allow or forbid reuse, so keep
the request rate low (see "Request budget") and re-check the terms before you
go to a wide launch.

Every request sends `User-Agent: TotoPlanData/1.0 (+https://github.com/<owner>/totoplan-veri)`
and `Accept: application/json`, with a 15 s timeout and a size cap. Nothing is
ever sent with POST. The code asks each URL at most once per run.

Dealer and bookmaker names stay in this folder. They never appear in
`bulten.json`, in the app, or in any text the app shows.

## 1. Operator programme: `https://webapi.sportoto.gov.tr`

Use plain HTTP; the operator's www site blocks headless browsers.

| What | URL | Notes |
|---|---|---|
| Seasons | `/api/GameRound/GetGameRoundYears` | `object: [{year: "2026/2027"}, ...]`. Newest first. |
| Rounds | `/api/GameRound?year=2026/2027&isPublished=true` | Not sorted. `roundCloseDate` is Turkey local time (UTC+3, no zone suffix). `name` is "23. Oyun Programı" (last season: "N. Hafta"). |
| Matches | `/api/GameMatch/GetGameMatches/?gameRoundId=1550` | 15 items in programme order. Item `id` is 0, so the array order is the order. Data is in `match`. |
| Results | `/api/GameResult/GetGameResultByGameRoundId?Id=1549` | `{fifteenWinCount, fifteenWinPrize, ...}`. Prize is **per winning column** in TL. `object` is null while the round is open. The answer carries `id: 0`, so map it by the request `Id`. |

Every answer is wrapped as `{object, status, message, isSucceed, isFailed}`. The
code requires `isSucceed`.

Facts used:

* `match.externalMatchId` is the join key with the dealers when they give it
  (early in the week they give 0/null and the join falls back to programme order
  + kick-off + a team word, see 2) and with the odds sources (see 3).
* `match.date` is local Turkey time. `closes_at` is `roundCloseDate` converted to
  UTC. The programme closes 5 minutes before the first kick-off; the run
  warns when it does not.
* `match.tournamentId`: 1 Süper Lig, 45 Bundesliga, 43 Premier League,
  143 Serie A, 3 UEFA. Other ids give `league: null`.
* The logo URL `.../TeamsLogo/375/1_53.png` has the continuous programme number
  (375 = operator number 23 + 352 in 2026/27). It is the `program_no`. The
  dealers show the same number (checked on all four dealer sources).
  Fallbacks: the dealer number, then the iddaa date list (below), then the stored
  offset (number minus week, per season).
* Past rounds (before the last two or three) have no logo URL.
* Prize pool shares: 15 → 45 %, 14 → 18 %, 13 → 17 %, 12 → 20 %. The operator's
  15-tier amount of a round with no 15 winner is exactly its own 45 % share plus
  the carryover that came in. The test suite checks our chain against these
  figures (P18, P20, P21).

## 2. Play percentages (the "public" side of the value model)

Every dealer shows the shares of its own players, so the numbers differ: by a few
points once a programme has been on sale for a while, by tens of points on the
opening day. We normalise each source to 100 and publish the **volume-weighted mean of the
sources that answered** (see below), and only the count (`play_pct_sources`). No per-dealer number
is published. All four show the active programme only, so a source is used for
a round only when its closing time equals the round's.

| Source | URL | Join |
|---|---|---|
| iddaa (operator's platform) | `https://sportotov2.iddaa.com/SporToto` | `data.payinEndDate` = close; no ids: `events[].eventNo` = programme order, equal kick-off, shared team word. Integer %. |
| iddaa date list | `https://sportotov2.iddaa.com/SporToto/dateFilter` | `{payinEndDate, gameCycleNo}`; only for the number fallback. |
| Nesine | `https://st.nesine.com/v2/Program` | `d.programStartDate` = close; `matches[].bahiskod` = externalMatchId when non-zero, else `matchNo` = programme order + equal kick-off (`eventDateEpoch`) + shared team word; `percentage1/0/2`. Integer %. |
| Bilyoner | `https://apingw.bilyoner.com/sto/programs/active`, then `/sto/playratio?gcNo=<n>` | `eventVOs[].eventId` = externalMatchId when set, else `eventNo` = programme order + equal kick-off (`eventDate`) + shared team word; `count_1/0/2` with one decimal. A closed programme returns 400, so the second call is skipped unless the close matches. |
| Misli | `https://apivx.misli.com/api/web/v1/sportoto/active` | `data.draw.endDate` (epoch ms) = close; `events[].sgId` = externalMatchId when set, else `no` = programme order + equal kick-off (`date`) + shared team word; used only when `data.playRatio` is present. |

**How events are joined.** A non-zero id that the round knows wins. A non-zero
id the round does not know is rejected (it is another match; never fall back to
order). Early in the week the dealers have not yet been given the match ids
(0 or null); then an event joins by programme order only if its kick-off equals
the operator's and, when names are given, at least one distinctive word (accents
and Turkish letters folded, generic words such as fc, sk, united ignored) is
shared with the operator's home or away name, and the order's match must share
more words than any other match with the same kick-off. This catches two matches
with the same kick-off swapped (even when both share a word, such as Manchester),
and tolerates spelling differences. An id join is never overwritten by an order
join. Rejections are logged as info lines (at most 5 per source, then a count):
"kick-off differs", "teams differ", "unknown id", "no such match",
"match already joined". A source that cannot be parsed is only a warning.

Dated fact: 20 Dec 2026, the day programme 376 opened: Nesine `bahiskod` 0,
Bilyoner `eventId` null and Misli `sgId` missing for all 15 matches. On 17 Dec
the three dealers had ids; iddaa never has ids (it always joins by order).
Early in the week the sources can differ by tens of points on the same match
(opening-day samples are small), so the mean is less certain than later.

**Weights.** The mean is weighted by volume, because the dealers differ a lot in
size. No source publishes play counts (only percentages), so `VOLUME_WEIGHTS` in
`totoplan_data/sources/dealers.py` holds fixed weights that estimate each
source's share of play: nesine 0.55, bilyoner 0.20, iddaa 0.15, misli 0.10.
Per match, only the sources with a valid triple count; the weighted sum is
divided by the sum of the weights present, so a missing source does not pull the
result. A source id not in the table gets the smallest weight. These weights are
an estimate, not measured play counts, and the evidence below covers all games,
not Spor Toto alone:

* Rekabet Kurumu final decision 24-11/194-78 (29.02.2024): Nesine (D Elektronik)
  holds a dominant position in fixed-odds betting through virtual dealers.
* Similarweb 2023 (reported by Chambers): nesine.com was the 40th most visited
  site in Türkiye, bilyoner.com the 316th.
* Fast Company Türkiye 2023, most valuable internet companies: Nesine 1st
  (75 billion TL band), Bilyoner 6th (15 to 25 billion TL), Misli 10th
  (10 to 15 billion TL).
* Sayıştay 2024 audit of Spor Toto Teşkilat Başkanlığı: about 86 % of turnover
  goes through the 6 virtual dealers and about 14 % through 6,459 physical
  dealers; iddaa.com is the platform of the physical dealer network, not a
  virtual dealer (Rekabet decision 21-55/781-387).

Not used: Birebin (needs a guest-token POST) and Oley (blocks data-centre IPs).

Percentages disappear when a programme closes. The last values seen before the
close are kept in `data/state.json` and published for the closed bulletin
(48 h).

## 3. Odds → probabilities

### Open question, answered: iddaa event id = externalMatchId

17 Dec 2026, one live download of
`https://sportsbookv2.iddaa.com/sportsbook/events?st=1&type=0&version=0`
(696 events, 2.8 MB): the event field `i` equals the operator's
`externalMatchId` for **all 15 matches** of programme 375 (e.g. Galatasaray -
Alanyaspor: `i = 3392719`). All 15 have a market with `t == 1` (match result).
So the code joins **by id**, with no name matching.

### Providers (tried in this order; each only fills what is still missing)

1. **iddaa sportsbook** (primary): fields `i`, `hn`, `an`, `ci`, `d` (kick-off,
   unix seconds), `m[]`. The market with `t == 1` has `o[]` of
   `{no, odd, wodd, n: '1'|'0'|'2'}`. We use `odd`. `wodd` is about 2 % lower
   than `odd` (for example 1.07 vs 1.05, 6.77 vs 6.63) and equals the price Nesine
   shows; we do not use it.
2. **The Odds API** (optional, env `ODDS_API_KEY`): sport key per tournament,
   `regions=eu`, `markets=h2h`; names are matched with the team mapper. Used only
   for matches still missing. Its terms forbid redistributing raw data, so only
   derived probabilities are published. The remaining-requests header is logged
   (the key is never logged). When under 10 % of the quota remains, odds refresh
   at most every 12 h. It has no TFF 1. Lig key.

Note: the iddaa sportsbook feed lists only its current betting week (on
20 Dec 2026 its last kick-off was 21 Dec 23:45 Turkey time, 20:45 UTC). Odds for a programme a week
ahead therefore appear only when iddaa publishes them; until then `prob` is null
and the app shows no probability.

### Maths

* Hygiene: reject a line with any odd ≤ 1.01 or with an overround
  (Σ 1/o) outside 1.00..1.40. (A degenerate line of `[1, 8.79, 17.15]` was seen.)
* Margin removal: **power method**. Find k in [1, 3] with Σ (1/o_i)^k = 1 by
  bisection, p_i = (1/o_i)^k. iddaa margins are often 10-20 %.
* A match without odds gets `prob`, `prob_src` and `value` = null (no crowd
  estimate: the app would show it as odds). With odds `prob_src` is `"odds"`.
* `value[i] = prob[i] / (play_pct[i] / 100)`, 2 decimals (play % is floored at
  0.1 for the division).
* Odds are refreshed at most every 3 h.

## 4. Request budget

Per run, only when the gate says work is due (15 min near a close, otherwise
2 h): operator rounds 1 + matches 1 per open round + results only for rounds not
yet in the state; seasons once a day; dealers 4 (+1 Bilyoner ratio); odds 1 every
3 h. In the busy window that is about 100 requests a day per host, as designed.
The very first run also asks for the last 13 results (one time).

## 5. Legal notes (not legal advice)

* The iddaa bulletin is the licensed Turkish game's data, but the
  endpoints are not an offered API and we found no reuse licence. We publish only
  derived probabilities, never raw odds.
* There is no Nesine bulletin backup: Nesine's robots.txt (`User-agent: *`) disallows its
  API hosts (`bulten.nesine.com`, `api.nesine.com`, `apils.nesine.com`, `istatistik.nesine.com`),
  and we never read robots-disallowed hosts or paths. `st.nesine.com` (play percentages) is not
  on that list. `tests/test_source_hosts.py` pins this.
* No bookmaker or dealer name is shown in the app.
* The Odds API forbids redistributing the raw feed. We do not.
