// Runs the built scripts that watch the user's own play (window.__totoplan.play) against the mock pages in dev/mock
// (offline, synthetic):
//
//   node dealers/dev/play-mock.mjs            # every scenario
//   node dealers/dev/play-mock.mjs misli      # only the scenarios whose name contains "misli"
//
// The mock pages are served at the dealers' addresses through request routing; every other request is refused and counts
// as a failure, so nothing reaches the network. Exit code 0 when everything passes, else 1. Needs playwright.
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
const read = (p) => fs.readFileSync(p, 'utf8');
const manifest = JSON.parse(read(path.join(root, 'manifest.template.json')));
const scriptOf = (id) => read(path.join(root, path.basename(new URL(manifest.dealers.find((d) => d.id === id).script_url).pathname)));

// ready: the form is drawn. confirm: the step that the first press opens. first, play: the controls that only the simulated
// user presses. end: the view or window that tells the user what came of a play; close: its way out.
const SITES = {
  nesine: {
    start: 'https://www.nesine.com/sportoto', blocks: 4, ready: '#m-c-0-0-0',
    first: '[data-test-id="actions"] button[title="Hemen Oyna"]', confirm: '[data-test-id="actions"] button[title="Onayla"]',
    play: '[data-test-id="actions"] button[title="Onayla"]', end: '#sportoto-snapshot .result, .x9f2', close: '.x9f2 button',
  },
  misli: {
    start: 'https://www.misli.com/spor-toto', blocks: 5, ready: '.superTototMobileWrap .bets, tr.couponItem',
    first: '.actionsFooter .btn-play, .STPlayBtn', confirm: '.superTototMobileWrap.preview, .STBtnWrap button.save-btn',
    play: '.actionsFooter .btn-play, .STPlayBtn', end: '#mSportoto', close: '#mSportoto .m-close',
  },
  iddaa: {
    start: 'https://www.iddaa.com/spor-toto', blocks: 4, ready: 'button[aria-pressed], #column1-1-1',
    first: '#page .bar button:text-is("Onayla")', confirm: 'h2:text-is("Bilet Onay"), button[aria-label="Seçimlere dön"]',
    play: '.bar button:text-is("Hemen Oyna")', end: 'h2:text-is("Tebrikler!"), #common-dialog', close: '#common-dialog button:text-is("Kapat")',
  },
};
for (const id of Object.keys(SITES)) Object.assign(SITES[id], { script: scriptOf(id), mock: read(path.join(here, 'mock', id + '.html')) });

const PROGRAM = 377;
// A normal phone user agent: Misli has no windows at all for one that says HeadlessChrome.
const PHONE = { ...devices['Pixel 7'], locale: 'tr-TR', timezoneId: 'Europe/Istanbul' };
PHONE.userAgent = PHONE.userAgent.replace('HeadlessChrome', 'Chrome');
const DESKTOP = { viewport: { width: 1280, height: 900 }, userAgent: devices['Desktop Chrome'].userAgent.replace('HeadlessChrome', 'Chrome'), locale: 'tr-TR' };

// ---- sample coupons (mask 1 = '1', 2 = 'X', 4 = '2') ----
const single = (shift) => Array.from({ length: 15 }, (_, i) => 1 << ((i + shift) % 3));
const widen = (block, rows, mask) => block.map((m, i) => (i < rows ? mask : m));
function coupon(blocks) {
  const columns = blocks.reduce((s, b) => s + b.reduce((p, m) => p * ((m & 1) + ((m >> 1) & 1) + ((m >> 2) & 1)), 1), 0);
  return { blocks, columns, price_try: columns * 10, program_no: PROGRAM };
}
const ONE = coupon([single(0)]);
const TWO = coupon([widen(single(1), 2, 7), single(2)]);
const FULL = (site) => coupon(Array.from({ length: SITES[site].blocks }, (_, i) => widen(single(i), i, 3)));

function check(cond, what, got) {
  if (!cond) throw new Error(what + (got === undefined ? '' : ' -> ' + JSON.stringify(got)));
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- the mock "server" and one browser page per scenario ----
const REFUSAL = 'Bakiyeniz yetersiz.';
function serve(site, server) {
  const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify(body) });
  return async (route) => {
    const u = new URL(route.request().url());
    const at = u.host + u.pathname;
    if (SITES[site].start === u.origin + u.pathname) return route.fulfill({ contentType: 'text/html; charset=utf-8', body: SITES[site].mock });
    if (u.pathname.includes('kuponlarim')) return route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><p>mock</p>' });
    if (u.pathname === '/favicon.ico') return route.fulfill({ status: 204 });
    if (u.pathname === '/mock/play') { server.playClicks++; return route.fulfill({ status: 204 }); }
    // The public programme numbers that a fill reads, and the page's own price check at Nesine.
    if (at === 'st.nesine.com/v2/Program') return json(route, { d: { pNo: PROGRAM } });
    if (at === 'apivx.misli.com/api/web/v1/sportoto/active') return json(route, { data: { draw: { drawNumber: PROGRAM } } });
    if (at === 'sportotov2.iddaa.com/SporToto') return json(route, { data: { gameCycleNo: PROGRAM } });
    if (at === 'www.nesine.com/v1/Calculate/CalculateWeb') return json(route, { sc: 200, d: { playable: true } });

    if (!['www.nesine.com/SporToto/Play', 'www.misli.com/api/web/v1/sportoto/purchase', 'www.iddaa.com/mock/purchase'].includes(at)) {
      server.other.push(route.request().method() + ' ' + u.href);
      return route.abort();
    }
    server.playRequests++;
    const how = server.play === 'held' ? await server.held : server.play;
    if (how === 'hang') return undefined;
    if (how === 'lost') return route.abort('failed');
    if (/^\d+$/.test(how)) return route.fulfill({ status: Number(how), body: '' });
    // "400 body": this status, with the refusal in words.
    const refused = /^(?:(\d+) body|refuse)$/.exec(how);
    const status = refused ? Number(refused[1] || 200) : 200;
    if (site === 'nesine') {
      if (refused) return json(route, { statusCode: 400, exceptionInfoList: [{ code: '1', message: REFUSAL }] }, status);
      if (how === 'ghost') return json(route, { statusCode: 500, data: { B: '1' }, exceptionInfoList: [{ code: 'ghost' }] });
      if (how === 'redirect') return json(route, { statusCode: 500, RedirectUrl: '/kuponlarim/sportoto' });
      if (how === 'check') return json(route, { statusCode: 500, exceptionInfoList: [{}] });
      return json(route, { statusCode: 200, data: { B: '1' } });
    }
    if (site === 'misli') {
      if (refused) return json(route, { success: false, data: null, error: [{ code: 'misli.2', message: REFUSAL }] }, status);
      return json(route, how === 'odd' ? { data: null } : { success: true, data: null });
    }
    if (refused) return json(route, { isSuccess: false, error: { message: REFUSAL } }, status);
    return json(route, how === 'odd' ? { isSuccess: false } : { isSuccess: true, info: how === 'queued' ? 'Kuponun sıraya alındı.' : null });
  };
}

async function open(browser, site, { mock = {}, server = {} } = {}) {
  const srv = { play: 'played', playRequests: 0, playClicks: 0, other: [], ...server };
  // A 'held' answer waits until the scenario says what it is: srv.release(how).
  srv.held = new Promise((resolve) => { srv.release = resolve; });
  const context = await browser.newContext(mock.desktop ? DESKTOP : PHONE);
  await context.addInitScript((m) => { window.__mock = m; }, mock);
  await context.route('**/*', serve(site, srv));
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  // userClicks: how often the simulated user pressed a play or confirm control; the page must count no more than that.
  const t = { site, page, context, server: srv, errors, desktop: !!mock.desktop, userClicks: 0 };
  await load(t);
  return t;
}

// Like the app: load the start page, wait for the form, inject.
async function load(t) {
  await t.page.goto(SITES[t.site].start);
  await t.page.waitForSelector(SITES[t.site].ready);
  await inject(t);
}
const inject = (t) => t.page.evaluate(SITES[t.site].script);
const fill = async (t, c) => {
  const f = await t.page.evaluate((x) => window.__totoplan.fill(x), c);
  check(f.ok, 'fill', f);
};
const watch = (t, c) => t.page.evaluate((columns) => window.__totoplan.play.watch({ columns }), c.columns);
const state = (t) => t.page.evaluate(() => window.__totoplan.play.state());

async function watched(t, c) {
  const w = await watch(t, c);
  check(same(w, { ok: true }), 'watch', w);
}
async function armedFill(t, c) {
  await fill(t, c);
  await watched(t, c);
}
async function refusedWatch(t, c, reason) {
  const w = await watch(t, c);
  check(same(w, { ok: false, reason }), 'watch refused: ' + reason, w);
  await expectState(t, null, null, { armed: false });
}
async function expectState(t, outcome, message = null, { armed = true, view } = {}) {
  const s = await state(t);
  check(s.ok && s.armed === armed && s.outcome === outcome && s.message === message && (!view || s.view === view), 'play state', s);
}
// Like the app, asks until the outcome is there.
async function until(t, outcome) {
  let s;
  for (let i = 0; i < 200; i++) {
    s = await state(t);
    if (s.outcome === outcome) return s;
    await new Promise((r) => setTimeout(r, 25));
  }
  check(false, 'no outcome ' + outcome, s);
}

// Only the simulated user (Playwright) presses the dealers' play and confirm controls.
async function userClick(t, selector) {
  t.userClicks++;
  await t.page.click(selector);
}
async function toConfirm(t) {
  await userClick(t, SITES[t.site].first);
  await t.page.waitForSelector(SITES[t.site].confirm);
}
const pressPlay = (t) => userClick(t, SITES[t.site].play);
const playEnd = (t) => t.page.waitForSelector(SITES[t.site].end);
const closeWindow = (t) => t.page.click(SITES[t.site].close);
async function playAndSee(t) {
  await pressPlay(t);
  await playEnd(t);
}
const goTo = (t, p) => t.page.evaluate((x) => history.pushState({}, '', x), p);
// The page's own way to another path in the same document, without the form, and the way back to the same form.
const leave = (t, p) => t.page.evaluate((x) => {
  history.pushState({}, '', x);
  window.__form = document.querySelector('#sportoto-snapshot, #app, #page');
  window.__form.remove();
}, p);
const comeBack = (t, p) => t.page.evaluate((x) => { history.pushState({}, '', x); document.body.prepend(window.__form); }, p);
// Puts an element with these words on the page, and takes such elements off again.
const put = (t, html, at = 'body') => t.page.evaluate(([h, a]) => {
  const d = document.createElement('div');
  d.className = 'put';
  d.innerHTML = h;
  document.querySelector(a).appendChild(d);
}, [html, at]);
const takeOff = (t) => t.page.evaluate(() => document.querySelectorAll('.put').forEach((e) => e.remove()));
// The user changes a coupon by hand: one more sign in the first match (twice as many columns), or another multiplier.
const oneMoreSign = (t) => t.page.click({
  nesine: '#m-c-0-0-1', misli: t.desktop ? 'tr.couponItem >> nth=0 >> input >> nth=1' : '.bets >> nth=0 >> .item >> nth=1',
  iddaa: t.desktop ? 'label[for="column1-1-0"]' : 'button[aria-pressed] >> nth=1',
}[t.site]);
const multiplyBy3 = (t) => (t.site === 'iddaa' && !t.desktop ? t.page.fill('#sporToto-multiplier', '3')
  : t.page.selectOption({ nesine: '#multiply-select', misli: '.selectWrap select, .STSelect select', iddaa: '#sporToto-multiplier-select' }[t.site], '3'));

const NESINE_CHECK = 'Beklenmeyen bir hata oluştu. Kuponlarım bölümünden kuponunuzun oynanıp oynanmadığını kontrol ediniz.';
const NESINE_GHOST = ("Kuponunuz oynanmak üzere Spor Toto Merkezi Bahis Sistemi'ne gönderilmiş ancak henüz cevap alınamamıştır. " +
  'Bir süre sonra Hesabım > Kuponlarım bölümünden kuponunuzun oynanmadığını kontrol ediniz. Kuponunuz oynanmadığı taktirde ' +
  'kupon tutarı bakiyenize yansıtılacaktır.');

// ---- scenarios ----
const scenarios = [];

for (const [site, mock, label] of [
  ['nesine', {}, ''], ['misli', {}, ''], ['misli', { desktop: true }, 'desktop: '], ['iddaa', {}, ''], ['iddaa', { desktop: true }, 'desktop: '],
]) {
  const play = (name, opts, run) => scenarios.push({ site, name: label + name, opts: { ...opts, mock: { ...mock, ...opts.mock } }, run });
  // iddaa.com is the only page whose refusals and presses the script reads.
  const pressed = site === 'iddaa' ? 'pressed' : null;
  const refusal = site === 'iddaa' ? ['refused', REFUSAL] : [null];
  // The way of the server that leaves a doubt, and what the page then says.
  const doubt = { nesine: ['check', NESINE_CHECK], misli: ['500', null], iddaa: ['500', null] }[site];

  play('filled, watched, confirmed by the user: played; the script clicks and sends nothing', { server: { play: 'held' } }, async (t) => {
    await fill(t, ONE);
    const sent = [];
    const note = (r) => sent.push(r.url());
    t.page.on('request', note);
    const clicks = await t.page.evaluate(() => window.__mock.scriptClicks);
    await watched(t, ONE);
    await expectState(t, null, null, { view: 'form' });
    check(sent.length === 0, 'watch and state send nothing', sent);
    t.page.off('request', note);
    await toConfirm(t);
    await expectState(t, null, null, { view: 'away' });
    await pressPlay(t);
    await expectState(t, pressed, null, { view: 'away' });
    t.server.release('played');
    await playEnd(t);
    await until(t, 'played');
    await expectState(t, 'played', null, { view: 'away' });
    check(await t.page.evaluate(() => window.__mock.scriptClicks) === clicks, 'no script click');
    check(t.server.playRequests === 1, 'one play', t.server.playRequests);
    if (site === 'misli' || t.desktop) {
      await closeWindow(t);
      await expectState(t, 'played', null, { view: 'form' });
    }
  });

  play('several blocks and a multiplier are the same coupon', {}, async (t) => {
    for (const c of [TWO, FULL(site)]) {
      await load(t);
      await armedFill(t, c);
      await multiplyBy3(t);
      await toConfirm(t);
      await playAndSee(t);
      await until(t, 'played');
    }
  });

  play('a coupon with another column count is not the watched one', {}, async (t) => {
    await armedFill(t, ONE);
    await oneMoreSign(t);
    // The app asks twice a second, and so sees the new count.
    await t.page.waitForTimeout(100);
    await expectState(t, null, null, { view: 'form' });
    await toConfirm(t);
    await playAndSee(t);
    await t.page.waitForTimeout(100);
    await expectState(t, null);
  });

  play('refused, then played on a second try', { server: { play: 'refuse' } }, async (t) => {
    await armedFill(t, ONE);
    await toConfirm(t);
    await playAndSee(t);
    await expectState(t, ...refusal);
    await closeWindow(t);
    await expectState(t, ...refusal, ...(refusal.length < 2 ? [null] : []), { view: 'away' });
    t.server.play = 'played';
    await playAndSee(t);
    await until(t, 'played');
    await expectState(t, 'played');
    check(t.server.playRequests === 2, 'two play requests', t.server.playRequests);
  });

  // [the server's way, the outcome, the dealer's text]
  const answers = {
    nesine: [['ghost', 'unsure', NESINE_GHOST], ['check', 'unsure', NESINE_CHECK], ['500', 'unsure', NESINE_CHECK],
      ['lost', 'unsure', NESINE_CHECK], ['400', 'unsure', NESINE_CHECK], ['400 body', 'unsure', NESINE_CHECK], ['refuse', null, null]],
    misli: [['500', 'unsure', null], ['408', 'unsure', null], ['lost', 'unsure', null], ['odd', 'unsure', null],
      ['refuse', null, null], ['400', null, null], ['400 body', null, null], ['500 body', null, null], ['401 body', null, null]],
    iddaa: [['queued', 'played', null], ['refuse', 'refused', REFUSAL], ['400 body', 'refused', REFUSAL], ['500 body', 'refused', REFUSAL],
      ['400', 'refused', null], ['odd', 'refused', 'Kupon oynanamadı.'], ['500', 'unsure', null], ['504', 'unsure', null],
      ['408', 'unsure', null], ['lost', 'unsure', null]],
  }[site];
  play('what each answer tells', {}, async (t) => {
    for (const [how, outcome, message] of answers) {
      await load(t);
      t.server.play = how;
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      const s = await state(t);
      check(s.armed && s.outcome === outcome && s.message === message, 'answer ' + how, s);
    }
  });

  play('a doubt stays after a refusal and can still become played', { server: { play: doubt[0] } }, async (t) => {
    await armedFill(t, ONE);
    await toConfirm(t);
    await playAndSee(t);
    await expectState(t, 'unsure', doubt[1]);
    await closeWindow(t);
    await expectState(t, 'unsure', doubt[1]);
    t.server.play = 'refuse';
    await playAndSee(t);
    await expectState(t, 'unsure', doubt[1]);
    await closeWindow(t);
    t.server.play = 'played';
    await playAndSee(t);
    await until(t, 'played');
    await expectState(t, 'played');
  });

  // Nesine tells it in the page only: there the app has to have seen it.
  if (site !== 'nesine') play('a doubt that nobody asked about before a refusal came is not lost', { server: { play: doubt[0] } }, async (t) => {
    await armedFill(t, ONE);
    await toConfirm(t);
    await playAndSee(t);
    await closeWindow(t);
    t.server.play = 'refuse';
    await playAndSee(t);
    await expectState(t, 'unsure', doubt[1]);
  });

  // The event stands for the browser's cache: the document is as the user left it.
  play('a page that comes back from the browser cache does not answer for its old coupon', {}, async (t) => {
    const comesBack = () => t.page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
    await armedFill(t, ONE);
    await comesBack();
    await expectState(t, null, null, { armed: false });
    // It still holds the coupon: the app watches it again, and the play is seen.
    await watched(t, ONE);
    await toConfirm(t);
    await playAndSee(t);
    await expectState(t, 'played');
    await comesBack();
    await refusedWatch(t, ONE, 'unexpected_page');
  });

  play('a reload ends the watch; the second coupon is watched anew', {}, async (t) => {
    await armedFill(t, ONE);
    await toConfirm(t);
    await load(t);
    await expectState(t, null, null, { armed: false, view: 'form' });
    for (const c of [ONE, TWO]) {
      await armedFill(t, c);
      await expectState(t, null);
      await toConfirm(t);
      await playAndSee(t);
      await until(t, 'played');
      await load(t);
    }
    check(t.server.playRequests === 2, 'two play requests', t.server.playRequests);
  });

  play('without a watch nothing is told; a watch is refused while a result still shows', {}, async (t) => {
    await fill(t, ONE);
    await toConfirm(t);
    await playAndSee(t);
    await t.page.waitForTimeout(100);
    await expectState(t, null, null, { armed: false, view: 'away' });
    await refusedWatch(t, ONE, 'unexpected_page');
    if (site === 'misli') await closeWindow(t); else await load(t);
    await watched(t, ONE);
    await expectState(t, null, null, { view: 'form' });
    for (const bad of [undefined, null, {}, { columns: 0 }, { columns: '1' }]) {
      const w = await t.page.evaluate((x) => window.__totoplan.play.watch(x), bad);
      check(same(w, { ok: false, reason: 'bad_coupon' }), 'a watch needs the column count', w);
    }
  });

  play('on another path the watch stays, but nothing there counts as a play', {}, async (t) => {
    const form = new URL(SITES[site].start).pathname;
    await armedFill(t, ONE);
    await leave(t, form + '/mac-sonuclari');
    await expectState(t, null, null, { view: 'away' });
    if (site === 'misli') await t.page.evaluate(() => { result.success = true; showResultWindow(); });
    else await put(t, site === 'nesine' ? '<div id="sportoto-snapshot"><h3>Kuponunuz oynanmıştır.</h3></div>'
      : '<div class="fixed inset-0"><h2>Tebrikler!</h2><p>Kuponun başarıyla oluşturuldu.</p><button>Spor Toto Kuponlarım</button></div>');
    await expectState(t, null, null, { view: 'away' });
    if (site === 'misli') await closeWindow(t); else await takeOff(t);
    await comeBack(t, form);
    await expectState(t, null, null, { view: 'form' });
    await toConfirm(t);
    await playAndSee(t);
    await until(t, 'played');
    // A play that is known stays known when the user goes elsewhere.
    await leave(t, form + '/mac-sonuclari');
    await expectState(t, 'played', null, { view: 'away' });
  });

  play('the view tells whether a coupon can be filled now', {}, async (t) => {
    await expectState(t, null, null, { armed: false, view: 'form' });
    await fill(t, ONE);
    await toConfirm(t);
    await expectState(t, null, null, { armed: false, view: 'away' });
    await load(t);
    await t.page.evaluate(() => { document.querySelectorAll('#sportoto-snapshot, #app, #page').forEach((e) => { e.innerHTML = ''; }); });
    await expectState(t, null, null, { armed: false, view: 'wait' });
    await goTo(t, '/baska-sayfa');
    await expectState(t, null, null, { armed: false, view: 'away' });
  });

  if (site === 'nesine') {
    play('a coupon that the user saves is not played', {}, async (t) => {
      await armedFill(t, ONE);
      await t.page.click('[data-test-id="actions"] button[title="Kaydet"]');
      await expectState(t, null, null, { view: 'away' });
      await t.page.click('[data-test-id="actions"] button[title="Kaydet"]');
      await t.page.waitForSelector('h3:text("kaydedilmiştir")');
      await expectState(t, null, null, { view: 'away' });
    });

    play('watch is refused while the page still asks about an earlier coupon', {}, async (t) => {
      await fill(t, ONE);
      await t.page.evaluate((x) => dialog(x), NESINE_CHECK);
      await refusedWatch(t, ONE, 'unexpected_page');
      await closeWindow(t);
      await watched(t, ONE);
    });

    play('the page moves to the played coupons: the new document knows nothing', { server: { play: 'redirect' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await Promise.all([t.page.waitForURL('**/kuponlarim/sportoto'), pressPlay(t)]);
      await inject(t);
      await expectState(t, null, null, { armed: false, view: 'away' });
    });

    play('once played, a later question in the page does not take it back', {}, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      await until(t, 'played');
      await t.page.evaluate((x) => { document.querySelector('#sportoto-snapshot').innerHTML = ''; dialog(x); }, NESINE_CHECK);
      await expectState(t, 'played');
    });

    play('only the page\'s own words, visible, count', {}, async (t) => {
      await armedFill(t, ONE);
      for (const html of [
        '<h3>Kuponunuzun oynanıp oynanmadığını kontrol ediniz.</h3>',
        '<div class="modal" style="display:none">Kuponunuzun oynanıp oynanmadığını kontrol ediniz.</div>',
      ]) {
        await put(t, html);
        await expectState(t, null);
        await takeOff(t);
      }
      for (const html of [
        '<h3>Kuponunuz oynanmadı.</h3>', '<h3>Kuponunuz oynanmamıştır.</h3>', '<h3>Kuponunuz oynanmak üzere gönderilmiştir.</h3>',
        '<p>Kuponunuz oynanmıştır.</p>',
        '<h3 style="display:none">Kuponunuz oynanmıştır.</h3>', '<div style="display:none"><h3>Kuponunuz oynanmıştır.</h3></div>',
        '<div style="visibility:hidden"><h3>Kuponunuz oynanmıştır.</h3></div>', '<h3>Özet <span style="display:none">Kuponunuz oynanmıştır.</span></h3>',
        '<p style="display:none">Henüz cevap alınamamıştır.</p>', '<p>Kuponunuz oynanmak üzere bekliyor.</p>',
      ]) {
        await put(t, html, '#sportoto-snapshot');
        await expectState(t, null);
        await takeOff(t);
      }
      await put(t, '<h2>KUPONUNUZ OYNANMIŞTIR.</h2>', '#sportoto-snapshot');
      await expectState(t, 'played');
    });

    for (const [what, words] of [
      ['played', '<div class="played"><h3>Kuponunuz Oynanmıştır</h3><p>Bol şanslar.</p></div>'],
      // It takes no clicks here, for the simulated user to go on beside it.
      ['asked about', `<div class="modal" style="position:fixed;inset:0;pointer-events:none"><p>${NESINE_CHECK}</p></div>`],
    ]) play(`a coupon of the other game, ${what} in the basket on the same page, counts for nothing`, {}, async (t) => {
      const basket = `<div id="nsn-basketCoupon">${words}</div>`;
      await fill(t, ONE);
      await put(t, basket);
      await watched(t, ONE);
      await expectState(t, null, null, { view: 'form' });
      await takeOff(t);
      await toConfirm(t);
      await put(t, basket);
      await expectState(t, null);
      check(t.server.playRequests === 0, 'nothing of ours was played', t.server.playRequests);
      // Our own play counts beside it.
      await playAndSee(t);
      await until(t, 'played');
    });
  }

  if (site === 'misli') {
    play('a coupon that the user saves is not played; other windows leave the form a form', {}, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await t.page.click('.save-btn, .btn-delete.ml-5');
      await t.page.waitForSelector('#SporTototSave');
      await expectState(t, null, null, { view: 'away' });
      await load(t);
      await t.page.evaluate(() => modal('m-contract', '<h2>Sözleşme</h2>'));
      await expectState(t, null, null, { armed: false, view: 'form' });
    });

    play('only the page\'s own words, visible, in its result window count', {}, async (t) => {
      await armedFill(t, ONE);
      // The error window holds the success words too, hidden.
      await t.page.evaluate(() => { result.error = ['Kuponunuz oynanmadı.']; showResultWindow(); });
      await expectState(t, null);
      await closeWindow(t);
      await put(t, '<h3>Kuponunuz başarıyla oynanmıştır.</h3>');
      await expectState(t, null);
      await takeOff(t);
      await t.page.evaluate(() => { result.success = true; showResultWindow(); });
      const words = (text) => t.page.evaluate((x) => { document.querySelector('#mSportoto .successMsg').textContent = x; }, text);
      for (const text of ['Kuponunuz oynanmadı.', 'Kuponunuz başarıyla oynanmadı.', 'Kuponunuz oynanmak üzere gönderildi.',
        'Kuponunuzun oynanıp oynanmadığını kontrol ediniz.']) {
        await words(text);
        await expectState(t, null);
      }
      await t.page.evaluate(() => { document.querySelector('#mSportoto').style.display = 'none'; });
      await words('Kuponunuz başarıyla oynanmıştır.');
      await expectState(t, null);
      await t.page.evaluate(() => { document.querySelector('#mSportoto').style.cssText = 'visibility:hidden'; });
      await expectState(t, null);
      await t.page.evaluate(() => { document.querySelector('#mSportoto').style.cssText = ''; });
      await expectState(t, 'played');
    });

    play('the request reaches the page\'s own limit: unsure, with what the error window says',
      { mock: { siteTimeout: 1000 }, server: { play: 'hang' } }, async (t) => {
        await armedFill(t, ONE);
        await toConfirm(t);
        await playAndSee(t);
        await expectState(t, 'unsure', 'Beklenmedik bir hata oluştu. Lütfen daha sonra tekrar deneyin.');
      });

    play('the page\'s own answer alone tells of a success; the next watch forgets it', { mock: { noResultWindow: true } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await pressPlay(t);
      await until(t, 'played');
      await armedFill(t, TWO);
      await expectState(t, null);
      // Known from the answer even when the user has gone on before the app asks.
      await toConfirm(t);
      await pressPlay(t);
      await t.page.waitForFunction(() => !document.querySelector('.superTototMobileWrap.preview, .save-btn'));
      await goTo(t, '/spor-toto/kuponlarim');
      await expectState(t, 'played');
    });

    play('the answer to another request of the page does not count', {}, async (t) => {
      await armedFill(t, ONE);
      await t.page.evaluate(() => window.$nuxt.$axios.interceptors.response.handlers.forEach((h) => h.fulfilled(
        { config: { url: 'sportoto/save' }, status: 200, data: { success: true } })));
      await expectState(t, null);
    });

    play('an answer from before the watch does not count', { mock: { noResultWindow: true } }, async (t) => {
      const buyElsewhere = () => t.page.evaluate(() => window.$nuxt.$axios.$post('sportoto/purchase', {}));
      await armedFill(t, ONE);
      await buyElsewhere();
      await expectState(t, 'played');
      await load(t);
      await armedFill(t, ONE);
      await buyElsewhere();
      await watched(t, ONE);
      await expectState(t, null);
    });

    play('a page whose interceptors cannot be listed: a success is still read', { mock: { noResultWindow: true, noHandlerList: true } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await pressPlay(t);
      await until(t, 'played');
    });

    play('the page\'s HTTP client comes later than its form', { mock: { noResultWindow: true, lateClient: 4000 } }, async (t) => {
      await armedFill(t, ONE);
      check(await t.page.evaluate(() => !window.$nuxt.$axios), 'no client yet');
      await t.page.waitForFunction(() => window.$nuxt.$axios);
      await expectState(t, null);
      await toConfirm(t);
      await pressPlay(t);
      await until(t, 'played');
    });
  }

  if (site === 'iddaa') {
    play('nobody is logged in: the press comes to nothing, after the login it counts', { mock: { loggedIn: false } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await pressPlay(t);
      await t.page.waitForSelector('h4:text("Üye Girişi")');
      await expectState(t, null, null, { view: 'away' });
      check(t.server.playRequests === 0, 'nothing is sent', t.server.playRequests);
      await t.page.click('button:text("Giriş Yap")');
      await expectState(t, null, null, { view: 'form' });
      await toConfirm(t);
      await playAndSee(t);
      await until(t, 'played');
    });

    play('a check of the page itself refuses with its own text', { mock: { localCheck: 'Lütfen eksik kolonları tamamlayınız.' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      await expectState(t, 'refused', 'Lütfen eksik kolonları tamamlayınız.');
      check(t.server.playRequests === 0, 'nothing is sent', t.server.playRequests);
    });

    play('an error window without words: unsure', { mock: { localCheck: ' ' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      await expectState(t, 'unsure');
    });

    play('the request reaches the page\'s own limit: unsure', { mock: { siteTimeout: 1000 }, server: { play: 'hang' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      await expectState(t, 'unsure');
    });

    play('a result that is closed before the app asks is still known', { server: { play: 'refuse' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await playAndSee(t);
      await closeWindow(t);
      await expectState(t, 'refused', REFUSAL);
      t.server.play = 'played';
      await playAndSee(t);
      if (t.desktop) await closeWindow(t); else await t.page.click('button[aria-label="Kapat"]');
      await expectState(t, 'played', null, { view: 'form' });
    });

    play('back to the signs while the request runs: the result still counts', { server: { play: 'held' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await pressPlay(t);
      await t.page.click('button[aria-label="Geri"], button[aria-label="Seçimlere dön"]');
      await expectState(t, 'pressed', null, { view: 'form' });
      t.server.release('played');
      await until(t, 'played');
    });

    play('no press: the confirm step, a disabled button, the page\'s other buttons, saving and the short code', { server: { play: 'held' } }, async (t) => {
      await armedFill(t, ONE);
      await toConfirm(t);
      await t.page.evaluate(() => {
        const b = [...document.querySelectorAll('.bar button')].find((x) => x.textContent === 'Hemen Oyna');
        b.disabled = true;
        b.click();
        b.disabled = false;
      });
      await expectState(t, null);
      await t.page.click('button:text("Kısa Kod")');
      if (!t.desktop) {
        await t.page.waitForSelector('h2:text("kısa kodunuz")');
        await expectState(t, null, null, { view: 'away' });
      }
      await load(t);
      await armedFill(t, ONE);
      await toConfirm(t);
      await t.page.click(t.desktop ? 'button[aria-label="Kuponu kaydet"]' : '#steps button[aria-label="Kuponu kaydet"]');
      await t.page.waitForSelector('text=Kaydedildi!');
      await expectState(t, null, null, { view: 'away' });
      check(t.server.playRequests === 0, 'nothing is sent', t.server.playRequests);
    });

    play('another game\'s play on the same page counts for nothing', { mock: { otherSlip: true }, server: { play: 'held' } }, async (t) => {
      await armedFill(t, ONE);
      await userClick(t, '#other-slip button');
      await t.page.waitForSelector('text=Kuponun başarıyla oynanmıştır.');
      await expectState(t, null, null, { view: 'form' });
      await closeWindow(t);
      await toConfirm(t);
      await t.page.evaluate(() => { document.getElementById('other-slip').style.zIndex = 9; });
      await userClick(t, '#other-slip button');
      await t.page.waitForSelector('text=Kuponun başarıyla oynanmıştır.');
      await expectState(t, null, null, { view: 'away' });
      await closeWindow(t);
      await pressPlay(t);
      await expectState(t, 'pressed');
      t.server.release('played');
      await until(t, 'played');
    });
  }
}

// ---- run ----
const only = process.argv[2];
const list = scenarios.filter((s) => !only || (s.site + ': ' + s.name).includes(only));
const browser = await chromium.launch();
const results = new Array(list.length);
let index = 0;
await Promise.all(Array.from({ length: 4 }, async () => {
  while (index < list.length) {
    const i = index++;
    const s = list[i];
    const t0 = Date.now();
    let t = null;
    let error = null;
    try {
      t = await open(browser, s.site, structuredClone(s.opts));
      await s.run(t);
      // In every scenario: no play or confirm click but the simulated user's, no request beyond the mock, no script error.
      for (let k = 0; k < 40 && t.server.playClicks < t.userClicks; k++) await new Promise((r) => setTimeout(r, 25));
      check(t.server.playClicks === t.userClicks, 'play clicks', [t.server.playClicks, t.userClicks]);
      check(t.server.other.length === 0, 'other requests', t.server.other);
      check(t.errors.length === 0, 'page errors', t.errors);
    } catch (e) {
      error = String(e.message).split('\n')[0].slice(0, 400);
    }
    if (t) await t.context.close();
    results[i] = { s, error, ms: Date.now() - t0 };
  }
}));
await browser.close();

for (const r of results) console.log(`${r.error ? 'FAIL' : 'ok  '} ${r.s.site.padEnd(6)} ${String(r.ms).padStart(6)} ms  ${r.s.name}${r.error ? '\n       ' + r.error : ''}`);
const failed = results.filter((r) => r.error).length;
console.log(`${results.length - failed} of ${results.length} passed`);
process.exit(failed || !results.length ? 1 : 0);
