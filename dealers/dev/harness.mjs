// Playwright harness for the dealer scripts. Run it yourself after a site change:
//
//   cd data-pipeline/dealers/dev
//   npm i playwright        (once; then: npx playwright install chromium)
//   node harness.mjs nesine desktop            # one dealer, desktop profile
//   node harness.mjs birebin pixel             # Pixel 7 device profile
//   node harness.mjs all desktop               # every dealer, one page load each
//
// What it does: loads the public coupon page (GET only, timezone Europe/Istanbul), injects the script twice
// (the second injection must change nothing), runs check(), then fill() with sample coupons, reads the page's own
// column count and price, runs one deliberate mismatch, one multiplier test, and clear().
// It never logs in, never submits, and never clicks a play or confirm button. The only page actions it
// performs itself are choosing a multiplier (to test that the script forces it back to 1).
//
// Options:  --out DIR   where screenshots and result.json go (default ./out)
//           --images    load images (default: images, fonts and media are not loaded, to keep the load small)
//           --script P  inject this file instead of the script named in manifest.template.json
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
let pw;
try { pw = require('playwright'); } catch { pw = require('/opt/node22/lib/node_modules/playwright'); }
const { chromium, devices } = pw;

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..');

const SITES = {
  nesine: { url: 'https://www.nesine.com/sportoto', blocks: 4, price: 'nesine' },
  bilyoner: { url: 'https://www.bilyoner.com/spor-toto', blocks: 4 },
  misli: { url: 'https://www.misli.com/spor-toto', blocks: 5 },
  iddaa: { url: 'https://www.iddaa.com/spor-toto', blocks: 4 },
  birebin: { url: 'https://www.birebin.com/spor-toto-oyna', blocks: 5 },
};

const args = process.argv.slice(2);
function opt(name, def) { const i = args.indexOf(name); if (i < 0) return def; const v = args[i + 1]; args.splice(i, 2); return v; }
const outDir = path.resolve(opt('--out', path.join(here, 'out')));
const scriptOverride = opt('--script', null);
const withImages = args.includes('--images'); if (withImages) args.splice(args.indexOf('--images'), 1);
const which = args[0] || 'all';
const profile = args[1] || 'desktop';
fs.mkdirSync(outDir, { recursive: true });

// ---- sample coupons. A coupon block is 15 masks: 1 = '1', 2 = 'X'/'0', 4 = '2'. ----
function cols(block) { return block.reduce((p, m) => p * ((m & 1) + ((m >> 1) & 1) + ((m >> 2) & 1)), 1); }
function coupon(blocks, program_no = null) {
  const columns = blocks.reduce((s, b) => s + cols(b), 0);
  return { program_no, blocks, columns, price_try: columns * 10 };
}
const single = (shift) => Array.from({ length: 15 }, (_, i) => 1 << ((i + shift) % 3));
const block3x3 = () => { const b = single(0); b[0] = 7; b[1] = 7; return b; };      // 9 columns
const block2187 = () => { const b = single(1); for (let i = 0; i < 7; i++) b[i] = 7; return b; }; // 3^7 columns
const mixed = (n) => [block2187(), block3x3(), ...Array.from({ length: n - 2 }, (_, i) => single(i))]; // 2187+9+singles

function scenarios(n, programNo) {
  return [
    { name: 'fill_1_single', coupon: coupon([single(0)], programNo) },
    { name: `fill_${n}_single`, coupon: coupon(Array.from({ length: n }, (_, i) => single(i)), programNo) },
    { name: 'fill_3x3_9cols', coupon: coupon([block3x3()], programNo) },
    { name: 'fill_2187cols', coupon: coupon([block2187()], programNo) },
    { name: `fill_mixed_${n}_blocks`, coupon: coupon(mixed(n), programNo) },
  ];
}

// Sets a multiplier of 3 on the page the way a user would (real select / typing). Returns what it did.
async function setPageMultiplier(page, site) {
  const sels = { nesine: '#multiply-select', misli: '#sporToto .STSelect select, .footers .actionsBody .selectWrap select', birebin: '#Misli', iddaa: '#sporToto-multiplier-select' };
  if (sels[site] && await page.locator(sels[site]).count()) { await page.selectOption(sels[site], '3'); return 'select=3'; }
  const txt = { bilyoner: '#multiplier', iddaa: '#sporToto-multiplier' };
  if (txt[site] && await page.locator(txt[site]).count()) { await page.fill(txt[site], '3'); return 'input=3'; }
  return null;
}
async function readPageMultiplier(page, site) {
  return page.evaluate((s) => {
    const q = { nesine: '#multiply-select', misli: '#sporToto .STSelect select, .footers .actionsBody .selectWrap select', birebin: '#Misli', iddaa: '#sporToto-multiplier-select, #sporToto-multiplier', bilyoner: '#multiplier' }[s];
    const e = document.querySelector(q); return e ? e.value : null;
  }, site);
}

async function runSite(browser, site, profile) {
  const cfg = SITES[site];
  // The script file name comes from the manifest template (nesine-1.js, later nesine-2.js, ...).
  const tmpl = JSON.parse(fs.readFileSync(path.join(root, 'manifest.template.json'), 'utf8'));
  const entry = tmpl.dealers.find((d) => d.id === site);
  const scriptPath = scriptOverride || path.join(root, path.basename(new URL(entry.script_url).pathname));
  const source = fs.readFileSync(scriptPath, 'utf8');
  // desktop: 1366x900. pixel: Pixel 7 device profile (mobile UA). pixel-desktopua: Pixel 7 screen with a desktop browser UA,
  // which is what the manifest's "user_agent": "desktop" asks the app's WebView to send.
  let opts = { viewport: { width: 1366, height: 900 } };
  if (profile === 'pixel') opts = { ...devices['Pixel 7'] };
  const mw = /^wide(\d+)$/.exec(profile); // wideNNN: desktop UA with a NNN px wide layout viewport (WebView desktop mode)
  if (mw) opts = { viewport: { width: +mw[1], height: 900 }, userAgent: devices['Desktop Chrome'].userAgent };
  if (profile === 'pixel-desktopua') opts = { ...devices['Pixel 7'], userAgent: devices['Desktop Chrome'].userAgent, isMobile: false, hasTouch: false };
  const ctx = await browser.newContext({ ...opts, timezoneId: 'Europe/Istanbul', locale: 'tr-TR' });
  const page = await ctx.newPage();
  const hosts = {}; let navs = 0;
  page.on('request', (r) => { const h = new URL(r.url()).host; hosts[h] = (hosts[h] || 0) + 1; if (r.isNavigationRequest() && r.frame() === page.mainFrame()) navs++; });
  if (!withImages) await page.route('**/*', (r) => (['image', 'media', 'font'].includes(r.request().resourceType()) ? r.abort() : r.continue()));
  const shot = (name) => page.screenshot({ path: path.join(outDir, `${site}-${profile}-${name}.png`) });
  const log = { site, profile, url: cfg.url, steps: [] };
  const step = (name, data) => { log.steps.push({ name, ...data }); console.log(`[${site}/${profile}] ${name}`, JSON.stringify(data)); };

  if (profile === 'blank') {
    // Offline negative test: a page that is not a coupon form. check() and fill() must refuse with a reason and change nothing.
    await page.setContent('<html><body><h1>Not a coupon</h1><input type="checkbox" id="x"></body></html>');
    await page.evaluate(source);
    const c = await page.evaluate(() => window.__totoplan.check());
    const f = await page.evaluate(() => window.__totoplan.fill({ blocks: [Array(15).fill(1)], columns: 1, price_try: 10 }));
    const k = await page.evaluate(() => window.__totoplan.clear());
    step('blank_page', { check: c, fill: f, clear: k, pass: c.ok === false && !!c.reason && f.ok === false && f.reason === c.reason && k.ok === false });
    log.page_loads = 0; log.pass_all = log.steps.every((x) => x.pass !== false); await ctx.close(); return log;
  }
  await page.goto(cfg.url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(6000);
  await page.evaluate(source);
  const idem = await page.evaluate((src) => { const a = window.__totoplan; (0, eval)(src); return { same_object: window.__totoplan === a, dealer: a && a.dealer, version: a && a.version }; }, source);
  step('inject_twice', { ...idem, pass: idem.same_object === true && idem.version === Number(/var VERSION = (\d+)/.exec(source)[1]) });

  // Wait (max 25 s) until the form is there.
  let chk = null;
  for (let i = 0; i < 25; i++) {
    chk = await page.evaluate(() => window.__totoplan.check());
    if (chk.ok || !['form_not_found', 'layout_mismatch', 'price_not_found'].includes(chk.reason)) break;
    await page.waitForTimeout(1000);
  }
  step('check', { ...chk, pass: chk.ok === true && typeof chk.program_checked === 'boolean' });
  await shot('check');
  if (!chk.ok) { step('abort', { reason: chk.reason }); await finish(); return log; }

  const n = cfg.blocks;
  for (const sc of scenarios(n, chk.program_no)) {
    const t0 = Date.now();
    const r = await page.evaluate((c) => window.__totoplan.fill(c), sc.coupon);
    const good = r.ok && r.page_price_try === sc.coupon.price_try && (r.page_columns == null || r.page_columns === sc.coupon.columns);
    step(sc.name, { expect_columns: sc.coupon.columns, expect_price: sc.coupon.price_try, result: r, pass: good, ms: Date.now() - t0 });
    await shot(sc.name);
    // Birebin only knows the programme once its own draft exists (after the first click).
    if (chk.program_no == null) { const c2 = await page.evaluate(() => window.__totoplan.check()); if (c2.program_no != null) { chk = c2; step('check_after_first_fill', c2); } }
  }

  // Deliberate mismatch: the coupon claims one column more than it holds.
  {
    const c = coupon([single(0)], chk.program_no); c.columns += 1; c.price_try += 10;
    const r = await page.evaluate((x) => window.__totoplan.fill(x), c);
    step('mismatch_columns_plus_one', { result: r, pass: r.ok === false && r.reason === 'bad_coupon' });
  }
  // Wrong programme number must be refused when the page's programme is known.
  if (chk.program_no != null) {
    const c = coupon([single(0)], chk.program_no + 1);
    const r = await page.evaluate((x) => window.__totoplan.fill(x), c);
    step('program_mismatch', { result: r, pass: r.ok === false && r.reason === 'program_mismatch' });
  }
  // A coupon that demands a programme check must be refused when the page programme is unknown.
  if (chk.program_no == null) {
    const c = coupon([single(0)], 1); c.require_program = true;
    const r = await page.evaluate((x) => window.__totoplan.fill(x), c);
    step('require_program_unknown', { result: r, pass: r.ok === false && r.reason === 'program_unknown' && r.program_checked === false });
  }
  // Bad inputs must be refused without touching the page.
  {
    const r1 = await page.evaluate(() => window.__totoplan.fill({ blocks: [[1, 2, 3]] }));
    const r2 = await page.evaluate((m) => window.__totoplan.fill({ blocks: [Array(15).fill(0)] , columns: 0, price_try: 0 }), 0);
    step('bad_coupon', { r1, r2, pass: r1.reason === 'bad_coupon' && r2.reason === 'bad_coupon' });
  }
  // Multiplier forced back to 1.
  {
    await page.evaluate(() => window.__totoplan.clear());
    const did = await setPageMultiplier(page, site);
    await page.waitForTimeout(500);
    const before = await readPageMultiplier(page, site);
    const c = coupon([single(2)], chk.program_no);
    const r = await page.evaluate((x) => window.__totoplan.fill(x), c);
    const after = await readPageMultiplier(page, site);
    step('multiplier_forced_to_1', { set: did, before, after, result: r, pass: after === '1' && r.ok === true });
    await shot('multiplier');
  }
  // Clear.
  {
    const r = await page.evaluate(() => window.__totoplan.clear());
    await page.waitForTimeout(500);
    const left = await page.evaluate(() => ({
      // checkboxes that belong to the coupon (not cookie banners), active Bilyoner pills, pressed iddaa phone sign buttons
      checked: [...document.querySelectorAll('input[type=checkbox]:checked')].filter((e) => /^(m-c-|ch-|column)/.test(e.id) || e.closest('#sporToto')).length,
      active: document.querySelectorAll('.spor-toto-pill--active').length
        + [...document.querySelectorAll('button[aria-pressed="true"]')].filter((b) => /^[102]%/.test(b.textContent.trim())).length
        + document.querySelectorAll('.body .list ul.listInner > li div.bets div.item.active').length, // Misli phone template (current tab)
    }));
    if (site === 'misli') left.footer_columns = await page.evaluate(() => (document.querySelector('.colomCount small') || {}).textContent || null);
    step('clear', { result: r, left, pass: r.ok === true && left.checked === 0 && left.active === 0 });
    await shot('cleared');
  }

  await finish();
  return log;

  async function finish() {
    log.page_loads = navs; log.requests_by_host = hosts;
    log.pass_all = log.steps.filter((s) => 'pass' in s).every((s) => s.pass) && log.steps.some((s) => s.name === 'clear');
    await ctx.close();
  }
}

const browser = await chromium.launch();
const list = which === 'all' ? Object.keys(SITES) : [which];
const results = [];
for (const s of list) {
  if (!SITES[s]) { console.error('unknown dealer', s); process.exit(2); }
  try { results.push(await runSite(browser, s, profile)); }
  catch (e) { console.error(s, 'harness error', e.message); results.push({ site: s, profile, error: String(e.message) }); }
}
await browser.close();
fs.writeFileSync(path.join(outDir, `result-${which}-${profile}.json`), JSON.stringify(results, null, 1));
for (const r of results) console.log(r.site, r.profile, r.error ? 'ERROR ' + r.error : (r.pass_all ? 'ALL PASS' : 'SOME FAILED'), 'page_loads', r.page_loads);
