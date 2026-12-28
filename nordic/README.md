# Norway and Finland: coupons.json and results.json

`run_nordic.py` writes `site/no/v1/{coupons,results}.json` and
`site/fi/v1/{coupons,results}.json` for the Norwegian and the Finnish app. It runs
in the same workflow as the Turkish job, after it, and cannot stop it. Sources,
terms and limits: `../SOURCES.md`, sections 6 and 7.

## The switch

`nordic/config.json`, one entry per country:

```json
{"no": {"data": "on", "source": "norsk_tipping"},
 "fi": {"data": "off", "source": "manual"}}
```

For a country that is off no request is sent and both files say `"data": "off"`.

* To switch a country on, set its `data` to `"on"` and commit.
* To switch a country off, set its `data` to `"off"` and commit. From the next run
  on there is no request for it, both files say `"data": "off"` and the open rounds
  are gone. The app asks again after 6 hours (`next_check_after_s`). The steps in the
  GitHub web page, one by one: `../README.md`, "Norway and Finland".
* Any word other than `"on"`, and a missing entry, mean off.
* A config that cannot be read (a quote or a comma is missing, the file is gone) means
  off for both countries: the switch must also work for someone who makes a slip. The
  step then ends with exit code 2 and a warning in its log, on every run until the file
  is repaired.
* `"source": "manual"`: only the rounds typed by hand (below). While none is open or closed
  in the last 3 hours, `coupons.json` says `"data": "off"`, so that the apps ask for the
  matches and do not say that there is no round; it is read again after an hour. The typed
  results stay in `results.json`.
* `"source": "veikkaus"` (Finland) also needs `"permission": "<who gave it, and the
  day as YYYY-MM-DD>"`, with the real name and day in place of the part in `< >`.
  Without that the country stays off. Do not add it without a written permission of
  the operator.

## A Finnish round by hand: `manual/fi.txt`

Plain text, one block per round; `../README.md`, "Adding a Finnish round by hand", has the
steps in the GitHub web page.

| Line | Needed | Meaning |
|---|---|---|
| `round:` | yes, first | a new number for every round, at most 9 digits |
| `name:` | yes | the name of the round |
| `closes:` | yes | day.month.year hour:minute in Finnish time, at most 3 weeks ahead; no day of the week |
| `matches:` | yes | how many matches there are, 10 to 14; this decides the game |
| `Home - Away` | yes | one line per match in the order of the coupon |
| `price:` | no | one row in euros, `0,10`; else the price of the game |
| `row:` | no | the correct row: `1`, `X`, `2`, and `?` for a match not known yet |

The words also work in Turkish: `tur`, `ad`, `kapanış`, `maç`, `fiyat`, `sonuç`. A line that
starts with `#` is not read, and lines with only figures are skipped. Numbers in front of the
matches must count up from 1; with them each team may also stand on its own line, as on a copied
page. Anything else beside the teams (a league, a channel, a time, shares, odds) is a mistake.
What was read, and every mistake with its line in Turkish and in English, is in the log and on
the page of the run.

* A new round with a mistake is left out. One that was published stays as it was in the last run.
* A round that was taken out of the file (or of `fi.json`) is not published any more; until 35
  days after its close a warning says so. While `fi.txt` has a mistake such a round stays: perhaps
  only its first line is damaged.
* The apps know a round by its number alone. So a number stays in use until 40 days after the
  close, also when the round was taken out: other matches under it are refused, and so are the
  same matches under a new number.
* A new or changed closing time that is over needs a `row:`, and a `row:` is accepted from 100
  minutes after the close.
* A line before the first `round:`, a file that is not plain text (UTF-8), one of more than 1 MB
  or 100 rounds: then all typed rounds stay as they were and the step ends with exit code 2.

## A round by hand as JSON

The longer form, for both countries and with every field. Put it in `nordic/manual/no.json` or
`fi.json` (see `manual/example.json`): `{"rounds": [ ... ]}`. A round has the fields of
`coupons.json` without the computed ones (`status`, `is_default`):

| Field | Needed | Meaning |
|---|---|---|
| `game` | yes | `tipping` (12 matches); `vakio10`, `vakio11`, `vakio12`, `vakio` (13), `vakio14` |
| `round_id` | yes | positive number of at most 9 digits. The same as a loaded round's: the typed one wins |
| `title` | yes | text |
| `closes_at` | yes | ISO time with a zone, e.g. `2027-01-09T14:55:00Z` |
| `matches` | yes | exactly the game's count; each at least `home` and `away` |
| `kind` | no | Norway: `midweek`, `saturday`, `sunday` |
| `week` | no | taken from `closes_at` |
| `row_price` | no | the game's price; kroner (Norway) or cents (Finland) |
| `turnover`, `carryover`, `opens_at`, `cancelled` | no | |
| match: `league`, `kickoff`, `home_short`, `away_short`, `cancelled` | no | without `kickoff` there is no live window |
| match: `play_pct`, `expert_pct` | no | 3 numbers for 1, X, 2 that add to 97..103 |
| match: `prob` | no | 3 shares from odds that add to 1 |
| `results` | no | `[{"no": 1, "status": "FT", "home_goals": 2, "away_goals": 1, "result": "1"}]` |

A typed result has `status` `NS`, `LIVE` or `FT`; `result` is `"1"`, `"X"` or `"2"`
and only with `FT` (`official` is then true unless you say otherwise; `drawn: true`
for a sign drawn by lot, without a score). Matches you leave out are `NS`; over a loaded
round they keep the loaded result, so one missing sign can be typed alone.

A round with a mistake stays as it was in the last run, with a warning in the log; a new
one is left out. When the file is not valid JSON, all typed rounds stay as they were, the
loaded coupons and their results go on, and the step ends with exit code 2 on every run
until the file is repaired. To remove a round, take it out of the file.

## The files

`coupons.json` holds the open rounds and, for 3 hours after closing, the closed
ones. `results.json` keeps a round for 35 days after closing. A file is written when
something but the time changes, and at least every 6 hours while the source answers
(not when off). While matches are played `results.json` is written at least every 30
minutes, but only when the source spoke of every one of them in the last 20: the apps
say "delayed" when the file is older than 45 minutes. A file that does not pass
`nordic_data/validate.py` is never written; a single round that does not is left out
with a warning.

What a result says (Norway):

* `FT` only when the operator has confirmed the sign. It then counts whatever else is
  odd: a score that does not fit it is left out. Later only another confirmed sign can
  change it.
* `LIVE` has the running score of the 90 minutes.
* `NS` with `postponed: true`: the match was withdrawn (cancelled, stopped or moved) and
  its sign is not drawn yet. The match in `coupons.json` has `cancelled: true`. After the
  draw it is `FT` with `drawn: true` and no score.

Rate (`nordic_data/schedule.py`): the open coupons once an hour, every 15 minutes in
the 3 hours before a sale stop. Results: every tick while a match is due or played;
hourly from 4 hours after the last kick-off, every 6 hours after 48 hours, nothing
after 14 days or once the coupon is finished with 12 confirmed signs and its prizes.
At most 3 requests per run for Norway: the open coupons first; the results address when
those leave something open (a match without a score, withdrawn, or older than 100
minutes without a result).

What is known is kept in the state (`--state`). If the state is lost, damaged or older
than the published files (a deploy that failed), the rounds, signs and prizes of the
published files are taken over, so nothing that was published goes away and the coupon is
followed on. Only a state lost while the country is off cannot be brought back.

## Run and test

```
python3 -m unittest discover -s tests -p 'test_nordic_*.py'       # no network
python3 -I run_nordic.py --out /tmp/site --state /tmp/nordic.json --force
```

`--force` ignores the intervals (not the switch), `--countries no` runs one country,
`--now 2027-01-09T12:00:00Z` sets the clock. The Finnish source is only ever tested
with invented data.
