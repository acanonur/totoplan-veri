# Norway and Finland: coupons.json and results.json

`run_nordic.py` writes `site/no/v1/{coupons,results}.json` and
`site/fi/v1/{coupons,results}.json` for the Norwegian and the Finnish app. It runs
in the same workflow as the Turkish job, after it, and cannot stop it. Sources,
terms and limits: `../SOURCES.md`, sections 6 and 7.

## The switch

`nordic/config.json`, one entry per country:

```json
{"no": {"data": "on",  "source": "norsk_tipping"},
 "fi": {"data": "off", "source": "manual"}}
```

* To switch a country off, set its `data` to `"off"` and commit. From the next run
  on there is no request for it, both files say `"data": "off"` and the open rounds
  are gone. The app asks again after 6 hours (`next_check_after_s`). The steps in the
  GitHub web page, one by one: `../README.md`, "Norway and Finland".
* Any word other than `"on"`, and a missing entry, mean off.
* A config that cannot be read (a quote or a comma is missing, the file is gone) means
  off for both countries: the switch must also work for someone who makes a slip. The
  step then ends with exit code 2 and a warning in its log, on every run until the file
  is repaired.
* `"source": "manual"`: only the rounds typed by hand.
* `"source": "veikkaus"` (Finland) also needs `"permission": "<who gave it, and the
  day as YYYY-MM-DD>"`, with the real name and day in place of the part in `< >`.
  Without that the country stays off. Do not add it without a written permission of
  the operator.

## A round by hand

Put it in `nordic/manual/no.json` or `fi.json` (see `manual/example.json`):
`{"rounds": [ ... ]}`. A round has the fields of `coupons.json` without the computed
ones (`status`, `is_default`):

| Field | Needed | Meaning |
|---|---|---|
| `game` | yes | `tipping` (12 matches); `vakio10`, `vakio11`, `vakio12`, `vakio` (13), `vakio14` |
| `round_id` | yes | positive number. The same as a loaded round's: the typed one wins |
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
for a sign drawn by lot, without a score). Matches you leave out are `NS`.

A round with a mistake is left out with a warning in the log; the others are kept.
A file that is not valid JSON changes nothing (exit code 2, the old files stay).

## The files

`coupons.json` holds the open rounds and, for 3 hours after closing, the closed
ones. `results.json` keeps a round for 35 days after closing. A file is written when
something but the time changes, and at least every 6 hours while the source answers
(not when off). A file that does not pass `nordic_data/validate.py` is never
written.

Rate (`nordic_data/schedule.py`): the open coupons once an hour, every 15 minutes in
the 3 hours before a sale stop. Results: every tick while a match is due or played;
hourly from 4 hours after the last kick-off, every 6 hours after 48 hours, nothing
after 14 days. At most 3 requests per run for Norway.

## Run and test

```
python3 -m unittest discover -s tests -p 'test_nordic_*.py'       # no network
python3 -I run_nordic.py --out /tmp/site --state /tmp/nordic.json --force
```

`--force` ignores the intervals (not the switch), `--countries no` runs one country,
`--now 2027-01-09T12:00:00Z` sets the clock. The Finnish source is only ever tested
with invented data.
