# TESTED

## Automatic saving, Nesine and Misli (2026-12-21 and 22)

Scripts `nesine-2.js` and `misli-3.js`. **No save was ever made at a real dealer and nothing was logged in. `misli-3.js`, as it is now, was run on the live page, logged out; `nesine-2.js`, as it is now, was not.**

### In our mock pages only (2026-12-22, the current files)
- `node dealers/dev/autosave-mock.mjs` (from `data-pipeline`): 75 of 75 scenarios passed. Offline; the mock pages in `dev/mock` are written by us and served at the dealers' addresses by Playwright (Chromium, headless); any other request fails the scenario. Phone profile (Pixel 7) for both dealers, and Misli's desktop template.
  - Both: logged out (nothing prepared, the login opens); login unknown; three coupons with different blocks saved under their names; duplicate name refused; no answer (one request, not certain); page reload in the middle; login lost; a confirm label or play class on or around a save control (not pressed); abort, also during `prepare`; `diag` without digits.
  - Nesine: refusal; general and error-only texts; a campaign window with a slow save, a lost answer, a refusal and no word; a dialog that tells of a saved coupon; a button that is never disabled; a slow or redrawn button; a window during the calculation; abort during the calculation (`reload`); a dialog with a title and several lines; "Onayla" next to the name field; "played" text; other price; name too long; no `IsLogin`.
  - Misli: `success: false`; error popup of the save and of another request; popup without an answer; login lost after the press and while the dialog opens; time-out and network error; a rejected request that reaches the listener; success without text; save dialog that never loads; a window opened after the fill; other programme; missing Vue component; no `$auth`; desktop template.
- `python3 -m unittest` in `data-pipeline`: 282 tests passed (the bulletin and results pipeline, manifest, `autosave` field, script source checks, the mock runner).
- `node dealers/dev/harness.mjs all blank`: all five scripts refuse a page that is not a coupon form (offline).
- The app's loop (the Kotlin and the Swift runner) with these two scripts, from the opening of the page to the saved list, driven in Chromium against a server that counts every save (a harness outside this repository; Nesine, and Misli's phone and desktop templates): 443 scenarios on each platform. 10 of them are deliberate faults that the harness has to notice, and it did. In the other 433: 2,113 (Kotlin) and 2,112 (Swift) save requests; **no coupon was saved twice, no save was pressed before the progress was on the disk, no play or confirm control was clicked**, and no preview with a confirm button was left on a page that takes touches. The scenarios include stops, reloads, lost and late answers, hanging and ended pages, a full disk, the app in the background, lost logins, windows over the page, coupons saved by the user and the programme changing. One Kotlin line (the step name after a stop) changed later; 62 scenarios were repeated with it.
- The real Android screen (Robolectric, its web view connected to Chromium), 11 cases at each of the three pages: 30 of 33 as expected. The other 3 are one known limit: the user saves the coupon a stopped run left in the form and then taps "Devam et", and the coupon is saved a second time. The bar warns about it above that button.
- These runs led to a fix: after a stop between two coupons "Tek tek doldur" found no form at Nesine. The start page is now loaded; the fix was tried on the Android screen (6 of 6), on iOS it was only type-checked.
- The unit tests of the loop and the bar (Android, Swift package) use a scripted fake page. No device or emulator run; the iOS app target was not built with Apple's SDKs.

### Seen on Misli's live page, logged out (2026-12-22, the current file)
GET only; no play or save control was pressed. Phone and desktop templates, programme 376:
- `state()` said logged out, with the form there after 4 to 5 s; `check()` found the programme and 15 rows.
- `fill()` of 5 blocks with 1,693 columns was verified against the page's own count and price (3 s on the phone template, 1 s on the desktop one), and `clear()` left an empty form.
- A wrong programme number gave `program_mismatch`; `prepare()` gave `logged_out`.

### Seen on the live pages, logged out (2026-12-21, an earlier state of the two scripts)
GET only; no save was pressed and no save request was sent.
- Nesine and Misli (phone and desktop): `state()` said logged out with the form there; `fill()` of one coupon and `clear()` worked (programme 376, amount verified); a wrong programme number gave `program_mismatch`; `prepare()` gave `logged_out`.
- The app's loop (Kotlin and Swift, driving the pages in Chromium, not in an app) stayed in LOGIN on all three pages, filled and pressed nothing, and stopped when told to.
- Misli only: with a copy of the script whose login check was replaced, `prepare()` reached the save dialog with the name typed, on the phone and desktop templates, and `abort()` left the plain form. `confirm()` was never called.
- Misli only: the page's own request handling was tried with local failures (nothing sent). A request is given 30 s; a lost connection, a server error, the time limit and a 401 do not reach later code as errors; the time limit opens the page's error popup; a 401 leads to the login window.

### Only read, not tested
- **Nesine**: the save flow comes from copies of the page's code (14 December) and saved page markup (17 December). Unproven: `IsLogin()` when logged in; the preview, `#couponName` and its 20 characters, the second "Kaydet" and that it is disabled while its request runs; "Onayla" in play mode; the success view; the look of error dialogs and their texts; what happens with a duplicate name; the login redirect.
- **Misli**: unproven: the logged-in markers, the real save request and its answer, the success view, leaving the preview after a real save, and everything after the save button on both templates.
- The dealers' saved-coupon pages were not seen logged in.

The fill code of `nesine-2.js` and `misli-3.js` is the same source as in `nesine-1.js` and `misli-2.js` (the parts only gained lines). The other live results below are for those older files.

### Still to do
A supervised run by the owner with a real account at each dealer, on a phone: one coupon, then two; then check the saved list. Stop at the list and do not play.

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
