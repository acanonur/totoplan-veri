# TESTED

## Fill, play, next coupon (2026-12-23)

Scripts `nesine-4.js`, `misli-5.js` and `iddaa-2.js` (their `play` part reads what became of the coupon that the user plays). **We have tried nothing behind a dealer login: nothing was logged in and no coupon was played at a real dealer. These three files were not run on a live page. What the dealers' pages do after a real play is known from their page code only.**

The owner tested the previous test build on a real phone on 23 December 2026 and reported that it generally works. The new flow was not tried on a real account yet.

### In our mock pages only
The mock pages in `dev/mock` are our own copies of the markup that the scripts rely on. They do not prove that the real pages behave so.
- `node dealers/dev/play-mock.mjs` (from `data-pipeline`): 98 of 98 passed (Nesine 18, Misli 40, iddaa.com 40; Misli and iddaa.com on the phone and the desktop template). Offline, Chromium (headless) through Playwright. Only the simulated user clicks the play and confirm buttons.
- Once with Chromium's own page cache on: coupon 1 played, the played coupons opened, coupon 2 filled, then back twice. The old documents came back from the cache and no longer answered for coupon 1. Not tried in WebKit.
- `python3 -m unittest discover -s tests -t .` in `data-pipeline`: 285 tests passed (among them the mock runner, the build equality and the manifest tests).
- `node dealers/dev/harness.mjs all blank`: all five scripts refuse a page that is not a coupon form (offline).
- No device or emulator run of these scripts with the app.

### Seen on Misli's live page, logged out (2026-12-23, with version 4, since removed)
GET only: the browser stopped every other request. No play, confirm, save or login control was pressed. Phone and desktop templates, programme 376:
- `fill()` of two blocks was verified against the page's own count and price, and `clear()` left an empty form.
- The page's request library keeps its response handlers in a list (three of them), as the script expects.
- With a copy of the script whose login check was replaced (version 5 has no such check), answers to the purchase request that were made up in the browser (nothing was sent) were read as meant: `success: true` is played; a server error, no answer and a 408 are unknown, although the page's own handler swallows them; `success: false`, a 400 and the answer to another request are neither.
- Phone template: the page's own result window (`#mSportoto`), opened in the browser with made-up results, was read as meant: its success text is played; a refusal is neither; after a server error its text comes with "unknown". The desktop template had not loaded that window, so there only the answers were tried.

### Not tested
- Anything with a real account: the dealers' play and confirm buttons, Nesine's result view and question, the real purchase answer of Misli, iddaa.com's result and error windows.
- The markup of those views and windows on a live page (Misli's result window on the phone template was opened there, see above).

The fill code of `nesine-4.js`, `misli-5.js` and `iddaa-2.js` is word for word that of `nesine-1.js`, `misli-2.js` and `iddaa-1.js` (a test holds it). The live results below are for those older files.

### Still to do
A supervised run by the owner with a real account on a phone, at Nesine, Misli and iddaa.com: one coupon, then two. Note what the bar says after each play.

## Misli phone template (2026-12-20)

Date: 2026-12-20 (live public page, GET only, no login). Script `misli-2.js` (version 2), phone template plus desktop table.
Browser: Playwright, Chromium (headless), time zone `Europe/Istanbul`, locale `tr-TR`. Images, fonts and media not loaded.
Profiles: `pixel` = Pixel 7 device profile (412 px wide, mobile user agent, like the app's default WebView) and `wide980` = desktop user agent, 980 px layout (desktop table).
Output (screenshots, `result-misli-*.json`): kept on the test machine only.
The cookie dialog was neither accepted nor rejected; it stayed over the page in every run.

Why: the page's meta viewport is `width=device-width`, so a phone WebView always gets the phone template; `misli-1.js` (desktop table only) refused it with `mobile_template`.
The manifest no longer asks for a desktop user agent or `viewport_width` for Misli.

| Profile | Template served | Result |
| --- | --- | --- |
| pixel | phone (tabs, `div.item.active`) | all pass |
| wide980 | desktop table | all pass |

Steps that passed on both profiles: inject twice (same object, version 2); `check()` (ok, rows 15, blocks 5, programme 376 read, `program_checked` true);
`fill` of a one-column coupon, of 5 single-row blocks, of a 3x3 block (9 columns), of a 2,187-column block (3^7) and of a mixed 5-block coupon
(2,199 columns); in every case the page's footer column count and price equalled the coupon (for example 2,199 columns and 21.990,00 TL; 2,187 columns and 21.870,00 TL);
`bad_coupon` (columns plus one), `program_mismatch` and malformed coupons refused without touching the page; multiplier set to 3 first and back to 1 after `fill()`;
`clear()` ok (on pixel the footer read 0 columns; on wide980 no box stayed ticked).
Fill time on the phone template: about 1.5 s for one block, about 2.6 s for 5 blocks (desktop table: about 0.5 s).

Findings on the live phone page (3 page loads: 1 probe, 1 `pixel` run, 1 `wide980` run):
- Switching tabs keeps every tab's selections; the footer total is the sum over all tabs (a block with fewer than 15 chosen rows counts 0 columns).
- The trash button (`.btn-delete`) clears only the visible tab and opens no dialog. `clear()` therefore removes the active signs one by one on every tab and does not use the trash button.
- Clicking works behind the cookie dialog.

Not covered: a real Android WebView or iOS WKWebView, logged-in pages, the play button (never touched). Earlier results (2026-12-17) are below; their Misli rows are superseded by this section.

---

Date: 2026-12-17 (live public pages, no login).
Browser: Playwright 1.63.0, Chromium 158.0.8127.88 (headless), time zone `Europe/Istanbul`, locale `tr-TR`.
Profiles: `desktop` = 1366 x 900. `pixel` = Playwright's Pixel 7 device profile (412 x 839, mobile user agent, touch).
Extra Misli profiles: `pixel-desktopua` (Pixel 7 screen, desktop user agent) and `wide980` (desktop user agent, 980 px wide layout).
Images, fonts and media were not loaded (route abort) to keep page loads small. Scripts: `*-1.js`, version 1, sha256 in `manifest.json`.
Harness: `dev/harness.mjs`. Screenshots and the `result-*.json` files are kept outside the repo, on the
test machine only.

Nothing was logged in, submitted or purchased. No play or confirm button was clicked. The only page actions of the harness
itself were choosing a multiplier of 3 (to test that the script forces it back to 1). Oley was skipped (its edge blocks headless browsers).

## What each run checks

1. Inject the script twice. The second injection must leave the same `window.__totoplan` object (idempotent).
2. `check()`: form found, 15 rows x 3 inputs per block, block count, programme number.
3. `fill()` with: one single-row block; 4 single-row blocks (5 on Misli and Birebin); one 3x3 block (9 columns); one block of 2,187 columns (3^7);
   a mixed coupon of 2,187 + 9 + singles (2,198 or 2,199 columns). After each fill the page's own column count and price must equal the coupon.
4. Deliberate mismatch: a coupon that claims one column more than it holds must return `price_mismatch`.
5. Wrong programme number (page programme + 1) must return `program_mismatch` (only where the page programme is known).
6. Bad coupons (wrong length, mask 0) must return `bad_coupon`.
7. Multiplier: the page's multiplier is set to 3 first. After `fill()` it must be 1 and the price must match.
8. `clear()`: no coupon box stays ticked.
9. Offline `blank` test: a page that is not a coupon form must give `form_not_found` for `check()`, `fill()` and `clear()`.

## Results

| Dealer | desktop | pixel (Pixel 7) | Notes |
| --- | --- | --- | --- |
| Nesine | all pass | all pass | Same ids in both templates. Price read only (no column counter); `page_columns` is `null`. |
| Bilyoner | all pass | all pass | Tab switch and pill re-query works on both. `fill` of 4 blocks takes about 2.5 s. |
| Misli | all pass | REFUSED (`mobile_template`) | Superseded 2026-12-20: `misli-2.js` supports the phone template (see the top section). `misli-1.js` refused it. |
| iddaa.com | all pass | all pass | The phone template (tabs and `aria-pressed` buttons) is handled; 4 blocks take about 6 s there. |
| Birebin | all pass | all pass | `program_no` is `null` on the first `check()` and 375 after the first fill (dealer's own draft). |

Offline `blank` test: all five scripts refuse correctly (`form_not_found`).

Every line is in the `result-*.json` files. Per fill step the harness compared expected and page values, for example:
`fill_2187cols` on every passing run gave page columns 2187 (Nesine: price 21870 TL) and price 21870 TL; `fill_mixed` gave 2198 (4 blocks) or 2199 (5 blocks) columns.

### Failures and surprises (recorded, not hidden)

- Misli phone template: refused, as described above. A phone WebView therefore needs a desktop user agent AND a wide layout viewport for Misli. Not verified in a real WebView.
- First Bilyoner desktop run reported `clear` as failed. This was a harness bug (it counted a theme-switch button with `aria-pressed`, not a coupon pill). The harness was fixed and Bilyoner desktop was run again: all pass.
- Birebin's first desktop run skipped the programme-mismatch step because the programme is unknown before the first click. The harness now re-checks after the first fill, and the step passes.
- iddaa.com on the Pixel profile makes about 1,000 requests to a social-media tracker host during one page load (the site's own pixel). We did not block it.

## Page loads and requests

Page loads by this task (top-level navigations; each was one GET of the page): Nesine 4, Bilyoner 5, Misli 6, iddaa.com 4, Birebin 5. The limit was 20.
The first two loads of every site (desktop and Pixel) were DOM probes before the scripts existed. The rest were harness runs.

Requests made by the pages themselves (sub-resources, CDN, analytics) are many more than 40 per host on several hosts, in each single load,
for example (one load, from `result-*.json`): `cdnsc.nesine.com` 150 (Nesine desktop), `st.misli.com` 237 (Misli wide980), `s.iddaa.com` 139 (iddaa desktop),
`www.birebin.com` 57-69 (Birebin), `www.bilyoner.com` 35. These are the page's own loads, not requests we composed. The only requests the scripts
send themselves are one GET per page load to the public programme JSON (4 s timeout, no cookies):
`st.nesine.com/v2/Program`, `apingw.bilyoner.com/sto/programs/active`, `apivx.misli.com/api/web/v1/sportoto/active`, `sportotov2.iddaa.com/SporToto`.
So the "40 requests per host" limit was not kept if sub-resources are counted; the page-load limit was.

## Not covered

- A real Android WebView or iOS WKWebView (not available here). The Android WebView user agent was not run through the harness.
- Logged-in pages, and anything after the dealer's play button (never touched).
- The dealer's server-side limits at play time (2,500 columns per coupon, programme closing).
- Oley (manual mode, no script).

## Review fixes (after the first commit)

- Re-ran after the fixes (one page load per site): Nesine, Bilyoner, Misli (`wide980`), iddaa.com and Birebin all pass, plus the offline `blank` profile. The harness now fails if the second injection replaces the object, and if `check()` lacks `program_checked`.
- The deliberate column mismatch is now refused as `bad_coupon` (the coupon's own columns/price are checked against its blocks before the page is touched). Birebin no longer reads the dealer's draft, so its programme is never checked.
- Offline tests: `cd data-pipeline && python3 -m unittest -v` (manifest, hashes, schema, build output, signing).
