# Sources

Checked on 17 Dec 2026 from a US IP. All requests are plain `GET`, no login, no
cookie, no key. These are public but **undocumented** endpoints. They can change
without notice. **Terms:** iddaa.com's membership contract, clause 5.2.10, forbids
automated programs, robots, crawlers, data mining and copying or publishing the
content without permission (clause 8.8 asks for written permission). The agreements
of Nesine, Bilyoner and Misli that were read say nothing on robots or automated
software, but their clause 8.8 also forbids using the dealer's material without
written permission and publishing it on public web pages. All are written for
members. See section 5. Keep the request rate low (see "Request budget") and
re-check the terms before you go to a wide launch.

Every request sends `User-Agent: TotoPlanData/1.0 (+https://github.com/<owner>/totoplan-veri)`
and `Accept: application/json`, with a 15 s timeout (10 s in the results step) and a
size cap. Nothing is ever sent with POST. Each of the two scripts asks a URL at most
once per run; in a manual run both may ask the operator's match list, so twice.

Dealer and bookmaker names stay in this folder. They never appear in
`bulten.json`, `results.json`, in the app, or in any text the app shows.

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

### Result fields (used by `results.json`)

From `GetGameMatches`, per `object[i].match` (match i+1 of the programme):

| Field | Use |
|---|---|
| `fullTimeWin` | The sign: 1, 0 (draw) or 2; `null` = not known. 0 is a value, so test for `null`. Not believed earlier than 100 min after kick-off unless `noterWin` is 1. |
| `noterWin` | 1 = the sign was drawn by notary (postponed or cancelled match); the scores are then null. |
| `score.homeRegular`, `score.awayRegular` | Goals of the 90 minutes. A missing score is unknown, never 0. |
| `date` | Kick-off; a moved match follows this. |
| `externalMatchId` | Join key with the live source. 0 or a repeated id counts as unknown. |

The top-level `status` and `current` are not used. No running score or minute was
seen on this API. How soon after full time the sign appears has not been measured.

### Live scores (`results.json` only)

`GET https://apingw.bilyoner.com/mobile/live-score/event/v2/soccer?date=YYYY-MM-DD`
(checked 21 Dec 2026; the date is the Turkish calendar day of the kick-off; same
host as the play percentages). `competitions[].events[]`:

| Field | Use |
|---|---|
| `sbsEventId` | = `externalMatchId`; used only when a team name fits and home and away are not swapped. Without an id: equal kick-off and a shared team word on both sides, unique best match. |
| `competitions[].title` | A cup, knock-out, play-off or UEFA title (or none) means extra time is possible. |
| `homeTeam`, `awayTeam` | Only to check the join. |
| `matchStatus.type` | `FIXTURE`, `PLAYING`, `PLAYED`, `POSTPONED`, `SUSPENDED` were seen; an unknown type is only reported. |
| `matchStatus.display` | `47'`, `90+`, `MS` (finished), `ERT`, `YK`. A leading minute above 90 (also `105+`), or a text naming extra time or penalties, means normal time is over. What the source shows during extra time has not been observed. |
| `currentScore.home`, `.away` | Only integers count; missing is unknown. |
| `matchDate` | Turkey local time; only compared and logged. |

A match decided in extra time or on penalties **also ends as `PLAYED` / `MS`**, and
`currentScore` is then the score after extra time or the shoot-out, not that of the
90 minutes. So a finished match is taken as provisional `FT` only with display `MS`,
both scores, a competition that cannot have extra time, no sign of extra time before,
and not after it was still `LIVE` 130 minutes after kick-off (and not before 85
minutes after it). Otherwise it stays `LIVE` until the operator gives the sign, which
in every case replaces the provisional one. Observed traps: a match that stayed
`PLAYING` `90+` for two days, so `LIVE` can be stale until the operator decides;
`isLive` is 1 also for finished and postponed matches and is not used.
iddaa's live results are **not** used (section 5).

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
3 h. In the busy window that is up to about 100 requests a day for each dealer host and
about 200 for Bilyoner and for the operator (two URLs per run).
The very first run also asks for the last 13 results (one time).

The results step (`run_results.py`) comes on top, at most 4 live-score and 6
operator requests per run (usually one of each): the live source while a
started match is not finished (or finished provisionally, until 6 h after
kick-off), the operator from 105 min after a kick-off until the sign is there. With
a 5-minute tick in the live windows a match day is roughly one to two hundred
requests to each. A programme whose match ids are not in the state asks the
operator on every run until it is final; a finished programme is asked again in the
first quarter of even UTC hours for up to 48 h.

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

**iddaa.com terms.** The "Elektronik Platform Üyelik Sözleşmesi" of iddaa.com,
clause 5.2.10, lists among the forbidden uses of the platform (from a copy
saved on 14 Dec 2026): "Elektronik Platform’un üzerinde otomatik
program, robot, web crawler, örümcek, veri madenciliği (data mining) ve veri
taraması (data crawling) gibi "screen scraping" yazılımları veya sistemleri
kullanılması ve bu şekilde Elektronik Platform’da yer alan herhangi bir içeriğin
tamamının veya bir kısmının izinsiz kopyalanarak, yayınlanması veya
kullanılması." Clause 8.8 adds that the member will not use or publish the
platform's content, data included, without the system provider's written
permission. The contract is written for members.

**The three dealers.** The member or user agreements of Nesine, Bilyoner and Misli
that were read contain no wording on robots, scripts or automated software. Clause
8.8 of each (also written for members) keeps all rights in the written and visual
material on the dealer's game channels and forbids using it without the dealer's
written permission and copying or publishing it on public web pages. It does not
name data. Whether play percentages and live scores (Bilyoner) fall under it is not
settled here; it is the owner's risk, as with iddaa.

The pipeline **still reads iddaa's public pages**: odds (`sportsbookv2.iddaa.com`)
and play percentages and the programme date list (`sportotov2.iddaa.com`). Whether
to go on doing so is the owner's risk to decide. What could replace it, as the code
stands:

* Odds: The Odds API (already supported with `ODDS_API_KEY`; free quota, no TFF
  1. Lig).
* Play percentages: Nesine, Bilyoner and Misli are already read; the weights
  renormalise over the sources that answer.
* Programme number: the logo URL and the dealers' numbers come before the iddaa
  date list.

There is no setting that switches iddaa off; removing it is a small code change in
`sources/odds.py` (`provider_list`) and `sources/dealers.py` (`fetch_active`).
The live scores for `results.json` do not come from iddaa.

## 6. Norway (`run_nordic.py`, Tipping)

On since 28 December 2026, at the wish of the owner of this repo; `nordic/config.json` says how
it is now. The rest of this section is what happens when it is on.

Checked on 27 Dec 2026. `GET` only, no login, no cookie, no key.
`User-Agent: coupon-data-job/1.0` (no name, no address), 10 s timeout, half a minute for
all requests of a run together, size cap.
`api.norsk-tipping.no/robots.txt` answers 404.

| What | URL under `https://api.norsk-tipping.no/PoolGamesSportInfo/v1/api/tipping` | Used for |
|---|---|---|
| Open coupons | `/live-info` | `gameDays[]`: `dayType`, `game`. One coupon each for midweek, Saturday, Sunday; a coupon that is closed makes room for the next one of its day. |
| One coupon with results | `/game/resulted-and-closest-before-date?date=<UTC>` | The coupon whose sale stop is the nearest one strictly before the date; asked with our sale stop + 1 s and used only when the id is ours. |

The site's buying interface (`PoolGamesSportBet`) is never called. The two
addresses are the ones the operator's own page uses; they are not a documented or
offered API and can change without notice.

Fields read from `game`: `gameEngineBetObjectId` (round id),
`gameEngineFullTimeGameId` (8 Saturday, 9 Sunday, 10 midweek), `status` (`OPENED`,
`RESULTED`, `DONE`), `sales.fullTime.saleStopDate` and `saleAmount`,
`tips.fullTime.peoples`/`expert` (per cent, in the order of `matches` in the answer),
`prizes.fullTime` (only when `DONE`), and per match `gameEngineSortingNumber`,
`teams.*.webName`, `arrangement.name`, `date`, `withdraws.fullTime` (cancelled, stopped
or moved: `postponed` until the operator confirms the sign drawn by lot),
`status.gameEngineId`, `results.current`/`fullTime`. The half-time game is never read
into the files.

**Seen on a match day** (the midweek coupon of 30 December 2026, followed from its sale
stop to its prizes):

* The results address carries the coupon while it is played. `live-info` dropped it at the
  sale stop and listed the next coupon of that day within the hour. The code still works
  with either of the two, both or none.
* `status` of the coupon: `OPENED` while it is played, `RESULTED` when the last sign is
  confirmed, `DONE` a few minutes later.
* `status.gameEngineId` of a match: 0 not started, 6 first half, 31 half-time break,
  7 second half, 100 ended.
* `results` is empty before the kick-off. From the kick-off on `results.current` has the
  score, first of all 0-0. `results.halfTime` is confirmed during the break and never read.
  `results.fullTime` comes with the end, at first without the confirmation, which follows
  within minutes.
* `prizes.fullTime` has figures long before the end: the winners as if the scores of the
  moment were final. The operator's page calls them a forecast ("Premieprognose") until
  the coupon is `DONE`, and only then are they read.

**Never observed** (read from the operator's page code or unknown):

* extra time, a stopped match or one that was moved: a status id other than the five above
  is written in the log, with the raw values of the first two such matches. A score that
  comes with it counts as the running one; without a score the last known value stays;
* a match drawn by lot (`withdraws` was false in every sample);
* coupon status values other than those three: written in the log, and the coupon does not
  count as finished.

**Terms, as found.** The customer terms and game rules
(`norsk-tipping.no/bli-kunde/no/kundevilkaar-og-spilleregler`) have no clause on
copyright in site data, databases, automated reading or reuse by others, and they
bind customers. The privacy and cookie pages say nothing either. The only rights
line found is "(c) 2026 Norsk Tipping AS". No developer terms or API portal were
found, and there is no agreement with the operator. The public's and the experts'
percentages are the operator's own content, and Norwegian law protects databases
(åndsverkloven section 24): ask the operator for permission, and if it objects, switch
Norway off (below). No bookmaker name appears in the files.

**Rate.** `live-info` once an hour (about 24 a day), every 15 minutes in the 3 hours
before a sale stop, and on each tick while it still lists a coupon that is played; the
results address only for a coupon in play or waiting for its final result. At most 3
requests per run. Worked out for a normal week (three coupons, a tick every 5 minutes
during matches): about 25 requests on a day without matches, 65 to 150 on a match day
(30 December 2026, one coupon in the evening: about 70).

**Switch off:** `nordic/config.json`, `"no": {"data": "off", ...}`, commit; from the next
run on there is no request. The steps in the GitHub web page are in `README.md`
("Norway and Finland"). What was read before stays in `data/nordic/state.json` and in
the history of this repo; if the operator wants it gone, both must be cleaned too.

## 7. Finland (Vakio): the operator is not read

`nordic/config.json` has `"source": "manual"`: **no request is sent** to the operator. With
`"data": "off"` the app is told that there is no data, with `"on"` it gets the rounds that
somebody typed.

Why: nothing read allows a server job that feeds a third-party app. The operator's
customer terms ask for prior written consent to use the site's content (seen only as
a search extract; read the page). It describes its public interface on GitHub
(`veikkaus/sport-games-robot`), but the licence there (`Lisenssisopimus.md`, read on 28
December 2026) is for a customer's own games only and forbids commercial use and services
for third parties. App stores ask for specific permission, and `veikkaus.fi/robots.txt`
refuses some automated agents altogether. The owner decided on 28 December 2026 to ask the
operator by mail and to wait for a written yes. A yes "under the licence of the GitHub
project" is not one.

The parser (`nordic_data/sources/veikkaus.py`) is written from the documented shape
of two addresses (open rounds, popularity per round) and is tested with invented
data only; it has never been run against the operator. It gives no kick-off times, no
league and no results. The documents show no address for results; the kick-off time and the
league stand only in the answer about one single event (`UKK.md`, `/api/v1/sports/events/<id>`).

To read the operator automatically:

1. Get a **written** permission from the operator to read these two interfaces from
   a server and to republish the values in the app (the paid tier included).
2. Set `"fi": {"data": "on", "source": "veikkaus", "permission": "<who gave it, and the
   day as YYYY-MM-DD>"}`, with the real name and day in place of the part in `< >`.
3. Check the first answers by hand: the field names, the closing times, and that the
   operator accepts the request headers (`X-ESA-API-Key: ROBOT`).

Results would still be typed by hand.

**Rounds typed by hand** (`nordic/manual/fi.txt`, `"data": "on", "source": "manual"`): which
matches a round has, when it closes and what a row costs. Leave out the play percentages, the
turnover and the jackpot: those are the operator's own figures. Nothing read forbids typing a
list of matches, and a fixture list as such has no database protection in the EU (C-46/02,
*Fixtures Marketing v Veikkaus*); that is not a permission, so ask a lawyer before the app is
advertised in Finland.
