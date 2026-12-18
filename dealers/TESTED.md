# TESTED

Date: 2026-12-17 (live public pages, no login).
Browser: Playwright 1.63.0, Chromium 158.0.8127.88 (headless), time zone `Europe/Istanbul`, locale `tr-TR`.
Profiles: `desktop` = 1366 x 900. `pixel` = Playwright's Pixel 7 device profile (412 x 839, mobile user agent, touch).
Extra Misli profiles: `pixel-desktopua` (Pixel 7 screen, desktop user agent) and `wide980` (desktop user agent, 980 px wide layout).
Images, fonts and media were not loaded (route abort) to keep page loads small. Scripts: `*-1.js`, version 1, sha256 in `manifest.json`.
Harness: `dev/harness.mjs`. Screenshots and the `result-*.json` files are kept outside the repo, in
`/tmp/claude-0/s/590505664507/scratchpad/phase2-downloads/dealers/` (on the test machine only).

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
| Misli | all pass | REFUSED (`mobile_template`) | Phone template is not supported on purpose. With a desktop user agent on a Pixel-sized screen it is still the phone template. With a desktop user agent and a 980 px wide layout (`wide980`) all steps pass. |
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
