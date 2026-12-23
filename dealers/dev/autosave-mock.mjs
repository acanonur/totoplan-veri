// Runs the automatic saving of the built scripts, and their watching of the user's own play, against the mock pages in
// dev/mock (offline, synthetic):
//
//   node dealers/dev/autosave-mock.mjs            # every scenario
//   node dealers/dev/autosave-mock.mjs misli      # only the scenarios whose name contains "misli"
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

const SITES = {
  nesine: { start: 'https://www.nesine.com/sportoto', blocks: 4, script: scriptOf('nesine'), mock: read(path.join(here, 'mock', 'nesine.html')) },
  misli: { start: 'https://www.misli.com/spor-toto', blocks: 5, script: scriptOf('misli'), mock: read(path.join(here, 'mock', 'misli.html')) },
};
const PROGRAM = 377;
// A normal phone user agent: Misli has no dialogs at all for one that says HeadlessChrome.
const PHONE = { ...devices['Pixel 7'], locale: 'tr-TR', timezoneId: 'Europe/Istanbul' };
PHONE.userAgent = PHONE.userAgent.replace('HeadlessChrome', 'Chrome');
const DESKTOP = { viewport: { width: 1280, height: 900 }, userAgent: devices['Desktop Chrome'].userAgent.replace('HeadlessChrome', 'Chrome'), locale: 'tr-TR' };

// ---- sample coupons (mask 1 = '1', 2 = 'X', 4 = '2') ----
const single = (shift) => Array.from({ length: 15 }, (_, i) => 1 << ((i + shift) % 3));
const widen = (block, rows, mask) => block.map((m, i) => (i < rows ? mask : m));
function coupon(n, blocks) {
  const columns = blocks.reduce((s, b) => s + b.reduce((p, m) => p * ((m & 1) + ((m >> 1) & 1) + ((m >> 2) & 1)), 1), 0);
  return { name: `Toto Plan Kupon ${n}`, blocks, columns, price_try: columns * 10, program_no: PROGRAM, require_program: true };
}
const coupons = (site) => [
  coupon(1, [single(0)]),
  coupon(2, [widen(single(1), 2, 7), single(2)]),
  coupon(3, Array.from({ length: SITES[site].blocks }, (_, i) => widen(single(i), i, 3))),
];
const prepArgs = (c) => ({ name: c.name, columns: c.columns, price_try: c.price_try, program_no: c.program_no, block_count: c.blocks.length });

function check(cond, what, got) {
  if (!cond) throw new Error(what + (got === undefined ? '' : ' -> ' + JSON.stringify(got)));
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- the mock "server" and one browser page per scenario ----
function serve(site, server) {
  const json = (route, body) => route.fulfill({ contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify(body) });
  const html = (route, body) => route.fulfill({ contentType: 'text/html; charset=utf-8', body });
  return async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    const at = u.host + u.pathname;
    if (at === 'www.nesine.com/sportoto' || at === 'www.misli.com/spor-toto') return html(route, SITES[site].mock);
    if (at === 'www.nesine.com/uyelik/giris' || u.pathname.includes('kuponlarim')) return html(route, '<!doctype html><p>mock</p>');
    if (u.pathname === '/favicon.ico') return route.fulfill({ status: 204 });
    if (u.pathname === '/mock/play') { server.playClicks++; return route.fulfill({ status: 204 }); }
    if (at === 'www.nesine.com/SporToto/Play') {
      server.playRequests++;
      const how = server.play === 'held' ? await server.held : server.play;
      const refused = (status, extra) => route.fulfill({ status, contentType: 'application/json',
        body: JSON.stringify({ statusCode: status, exceptionInfoList: [{ code: '1', message: 'Bakiyeniz yetersiz.' }], ...extra }) });
      if (how === 'lost') return route.abort('failed');
      if (how === 'ghost') return json(route, { statusCode: 500, data: { B: '1' }, exceptionInfoList: [{ code: 'ghost' }] });
      if (how === 'redirect') return json(route, { statusCode: 500, RedirectUrl: '/kuponlarim/sportoto' });
      if (how === 'check') return json(route, { statusCode: 500, exceptionInfoList: [{}] });
      if (how === 'refuse') return refused(200, { statusCode: 400 });
      if (how === '400 body') return refused(400);
      if (how === '400' || how === '500') return route.fulfill({ status: Number(how), body: '' });
      return json(route, { statusCode: 200, data: { B: '1' } });
    }
    if (at === 'www.misli.com/api/web/v1/sportoto/purchase') {
      server.playRequests++;
      const how = server.play === 'held' ? await server.held : server.play;
      const answer = (status, body) => route.fulfill({ status, contentType: 'application/json', body });
      const no = JSON.stringify({ success: false, data: null, error: [{ code: 'misli.2', message: 'Bakiyeniz yetersiz.' }] });
      if (how === 'hang') return undefined;
      if (how === 'lost') return route.abort('failed');
      if (how === 'refuse') return answer(200, no);
      if (how === '400 body') return answer(400, no);
      if (how === '500 refuse') return answer(500, no);
      if (how === 'unauthorized') return answer(401, '{"success":false}');
      if (how === '400' || how === '408' || how === '500') return answer(Number(how), '');
      if (how === 'odd') return answer(200, '{"data":null}');
      return answer(200, '{"success":true,"data":null}');
    }
    if (at === 'st.nesine.com/v2/Program') return json(route, { d: { pNo: PROGRAM } });
    if (at === 'apivx.misli.com/api/web/v1/sportoto/active') return json(route, { data: { draw: { drawNumber: PROGRAM } } });
    if (at === 'www.nesine.com/v1/Calculate/CalculateWeb') {
      if (server.calculate === 'held') { await server.held; return json(route, { sc: 200, d: { playable: true } }); }
      return json(route, server.calculate ? { sc: 1, ml: [{ m: server.calculate }] } : { sc: 200, d: { playable: true } });
    }
    if (at === 'www.nesine.com/v1/SavedCoupon/Save') {
      server.saveRequests++;
      const body = JSON.parse(req.postData());
      const how = server.save === 'held' ? await server.held : server.save;
      const say = (sc, m, extra) => json(route, { sc, ml: [{ m }], ...extra });
      if (how === 'hang') return undefined;
      if (how === 'lost') return route.abort('failed');
      if (how === 'quiet') return json(route, { sc: 302 });
      if (how === 'refuse') return say(400, 'Günlük kayıt sınırına ulaştınız.');
      if (how === 'refuse on the form') return say(400, 'Günlük kayıt sınırına ulaştınız.', { backToForm: true });
      if (how === 'error text') return say(600, 'Bir hata oluştu.');
      if (how === 'generic') return json(route, { sc: 500 });
      if (how === 'played') return json(route, { sc: 500, played: true });
      if (server.saved.some((s) => s.name === body.couponName)) return json(route, { sc: 256, ml: [{ m: 'Bu isme sahip kayıtlı bir kuponunuz bulunmaktadır.' }] });
      server.saved.push({ name: body.couponName, blocks: body.blocks });
      return json(route, { sc: 200, d: { barcode: '1' } });
    }
    if (at === 'www.misli.com/api/web/v1/saved-sportoto-coupon/create-saved-st-coupon') {
      server.saveRequests++;
      const body = JSON.parse(req.postData());
      const refuse = (message, extra) => json(route, { success: false, data: null, error: [{ code: 'misli.1', message }], ...extra });
      const how = server.save === 'held' ? await server.held : server.save;
      if (how === 'hang') return undefined;
      if (how === 'network') return route.abort('failed');
      if (how === 'unauthorized') return route.fulfill({ status: 401, contentType: 'application/json', body: '{"success":false}' });
      if (how === 'silent') return refuse('Kayıt yapılamadı.');
      if (how === 'popup') return refuse('Sözleşme onayı gerekli.', { popup: true });
      if (how === 'popup only') return json(route, { popup: true, error: [{ message: 'Oturum doğrulanamadı.' }] });
      if (server.saved.some((s) => s.name === body.couponName)) return refuse('Bu isimde bir kuponunuz var.');
      const blocks = body.bets.map((b) => b.selections.slice(1, -1).split(',').map((s) => (s.includes('1') ? 1 : 0) | (s.includes('0') ? 2 : 0) | (s.includes('2') ? 4 : 0)));
      server.saved.push({ name: body.couponName, blocks, drawId: body.drawId, amount: Number(body.amount) });
      // 'noText': the reply shape that leaves the page without a success text.
      return json(route, { success: true, data: server.save === 'noText' ? { id: 1 } : null });
    }
    server.other.push(req.method() + ' ' + req.url());
    return route.abort();
  };
}

async function open(browser, site, { mock = {}, server = {}, clock = false } = {}) {
  const srv = { saved: [], saveRequests: 0, playRequests: 0, playClicks: 0, other: [], ...server };
  // A 'held' answer waits until the scenario says what it is: srv.release(how).
  srv.held = new Promise((resolve) => { srv.release = resolve; });
  const context = await browser.newContext(mock.desktop ? DESKTOP : PHONE);
  // Misli's save dialog is there at the first click, unless a scenario makes clicks get lost.
  await context.addInitScript((m) => { window.__mock = { lazyMisses: 0, ...m }; }, mock);
  await context.route('**/*', serve(site, srv));
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  if (clock) await page.clock.install();
  // userClicks: how often the simulated user pressed a play or confirm control; the page must count no more than that.
  const t = { site, page, context, server: srv, errors, clock, desktop: !!mock.desktop, userClicks: 0 };
  await load(t);
  return t;
}

// Like the app: load the start page, wait for the form, inject.
async function load(t) {
  await t.page.goto(SITES[t.site].start);
  await t.page.waitForSelector(t.site === 'nesine' ? '#m-c-0-0-0' : '.superTototMobileWrap .bets, tr.couponItem');
  await inject(t);
}
const inject = (t) => t.page.evaluate(SITES[t.site].script);
const call = (t, name, arg) => t.page.evaluate(([n, a]) => window.__totoplan.autosave[n](a), [name, arg]);
const fill = (t, c) => t.page.evaluate((x) => window.__totoplan.fill(x), c);
const state = (t) => call(t, 'state');

async function fillAndPrepare(t, c) {
  const f = await fill(t, c);
  check(f.ok, 'fill', f);
  return call(t, 'prepare', prepArgs(c));
}
async function saveOne(t, c) {
  const p = await fillAndPrepare(t, c);
  check(p.ok && p.step === 'name', 'prepare', p);
  const r = await call(t, 'confirm', { name: c.name });
  check(r.ok && r.certain === true && r.step === 'confirm', 'confirm', r);
}
async function further(t) {
  const n = await call(t, 'next');
  check(n.ok, 'next', n);
  if (n.reload) await load(t);
  return n;
}
async function saveAll(t, list) {
  for (let i = 0; i < list.length; i++) {
    await saveOne(t, list[i]);
    if (i < list.length - 1) await further(t);
  }
}
function checkStored(t, list) {
  check(t.server.saveRequests === list.length, 'save requests', t.server.saveRequests);
  check(same(t.server.saved.map((s) => [s.name, s.blocks]), list.map((c) => [c.name, c.blocks])), 'stored coupons', t.server.saved);
}
async function waitForRequest(t) {
  for (let i = 0; i < 200 && t.server.saveRequests === 0; i++) await new Promise((r) => setTimeout(r, 25));
  check(t.server.saveRequests === 1, 'one save request', t.server.saveRequests);
}
const wait = (t, ms) => t.page.clock.runFor(ms);

// After the click, with the save request at the "server": the pending answer of confirm() and whether it has come.
async function press(t, c) {
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  const p = { done: false };
  p.answer = call(t, 'confirm', { name: c.name }).finally(() => { p.done = true; });
  await waitForRequest(t);
  return p;
}
async function stillWaiting(t, p) {
  await state(t);
  check(!p.done, 'answered too early', p.done && await p.answer);
}
function checkAnswer(r, reason, certain, message) {
  check(!r.ok && r.step === 'confirm' && r.reason === reason && r.certain === certain && r.message === message, 'confirm', r);
}

// Spoils the control at sel, also one drawn later: a confirm label on a button around it, or a play class on it or around it.
const TRAPS = ['title around', 'class on it', 'class around'];
const trap = (t, sel, how) => t.page.evaluate(([s, h]) => {
  const spoil = () => document.querySelectorAll(s).forEach((el) => {
    if (el.dataset.trap) return;
    el.dataset.trap = h;
    if (h === 'class on it') { el.classList.add('btn-play'); return; }
    const box = document.createElement('div');
    if (h === 'title around') { box.setAttribute('role', 'button'); box.title = 'Onayla'; } else box.className = 'btn-play';
    el.replaceWith(box);
    box.appendChild(el);
  });
  new MutationObserver(spoil).observe(document.documentElement, { childList: true, subtree: true });
  spoil();
}, [sel, how]);

// What is left on the screen after a stop: no preview, no dialog, no confirm control.
async function checkNoPreview(t) {
  const s = await state(t);
  check(s.view === 'form', 'view after abort', s);
  const left = await t.page.evaluate(() => !!document.querySelector('.superTototMobileWrap.preview, .save-btn, #couponName, #SporTototSave, [title="Onayla"]'));
  check(!left, 'nothing of the preview is left');
}

// ---- scenarios ----
const scenarios = [];
const scenario = (site, name, opts, run) => scenarios.push({ site, name, opts, run });

for (const site of ['nesine', 'misli']) {
  scenario(site, 'logged out: state out, nothing is prepared, the login opens', { mock: { loggedIn: false } }, async (t) => {
    const s = await state(t);
    check(s.ok && s.login === 'out' && s.view === 'form', 'state', s);
    const c = coupons(site)[0];
    const p = await fillAndPrepare(t, c);
    check(!p.ok && p.reason === 'logged_out' && p.step === 'open', 'prepare', p);
    const r = await call(t, 'confirm', { name: c.name });
    check(!r.ok && r.reason === 'name_failed' && r.certain === true, 'confirm', r);
    const o = await (site === 'nesine'
      ? Promise.all([t.page.waitForURL('**/uyelik/giris?RedirectUrl=https%3A%2F%2Fwww.nesine.com%2Fsportoto'), call(t, 'openLogin')]).then((x) => x[1])
      : call(t, 'openLogin'));
    check(o.ok, 'openLogin', o);
    if (site === 'misli') {
      const after = await state(t);
      check(after.view === 'dialog' && await t.page.locator('#m-login').count() === 1, 'login dialog', after);
      check(await t.page.evaluate(() => window.__mock.loginSubmits) === 0, 'no login submit');
    }
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'three coupons with different blocks are saved', { mock: { lazyMisses: 1 } }, async (t) => {
    const list = coupons(site);
    const s = await state(t);
    check(s.login === 'in' && s.view === 'form' && s.checked === 0, 'state', s);
    await saveAll(t, list);
    checkStored(t, list);
    const end = await state(t);
    check(end.view === 'saved', 'view at the end', end);
    if (site === 'misli') check(t.server.saved.every((x) => x.drawId === PROGRAM), 'programme of the saves');
  });

  scenario(site, 'duplicate name is refused, certain', { server: { saved: [{ name: 'Toto Plan Kupon 1' }] } }, async (t) => {
    const c = coupons(site)[0];
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    const r = await call(t, 'confirm', { name: c.name });
    check(!r.ok && r.reason === 'dealer_message' && r.certain === true && /kuponunuz/.test(r.message), 'confirm', r);
    check(t.server.saveRequests === 1, 'one save request', t.server.saveRequests);
    await call(t, 'abort');
  });

  scenario(site, 'no answer: timeout, not certain, one request', { mock: { siteTimeout: 60000 }, server: { save: 'hang' }, clock: true }, async (t) => {
    const c = coupons(site)[0];
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    const pending = call(t, 'confirm', { name: c.name });
    await waitForRequest(t);
    const busy = await call(t, 'confirm', { name: c.name });
    check(!busy.ok && busy.reason === 'busy' && busy.certain === false, 'second confirm', busy);
    check((await state(t)).ok, 'state answers meanwhile');
    await t.page.clock.runFor(31000);
    const r = await pending;
    check(!r.ok && r.reason === 'timeout' && r.certain === false && r.step === 'confirm', 'confirm', r);
    check(t.server.saveRequests === 1, 'still one save request', t.server.saveRequests);
  });

  scenario(site, 'page reloaded in the middle: nothing pressed, the rest is saved', {}, async (t) => {
    const list = coupons(site);
    await saveOne(t, list[0]);
    await further(t);
    check((await fillAndPrepare(t, list[1])).ok, 'prepare');
    await load(t);
    const r = await call(t, 'confirm', { name: list[1].name });
    check(!r.ok && r.reason === 'name_failed' && r.certain === true, 'confirm after reload', r);
    check(t.server.saveRequests === 1, 'no further save', t.server.saveRequests);
    await saveOne(t, list[1]);
    await further(t);
    await saveOne(t, list[2]);
    checkStored(t, list);
  });

  scenario(site, 'login lost: no save', {}, async (t) => {
    const lose = () => t.page.evaluate(() => { window.__mock.loggedIn = false; if (window.$nuxt) window.$nuxt.$auth.loggedIn = false; });
    const c = coupons(site)[0];
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    await lose();
    const r = await call(t, 'confirm', { name: c.name });
    check(!r.ok && r.reason === 'logged_out' && r.certain === true, 'confirm', r);
    // The app's runner calls abort() after logged_out; the scripts leave the preview open until then.
    check((await state(t)).view === 'preview', 'preview still open');
    await call(t, 'abort');
    const p = await fillAndPrepare(t, c);
    check(!p.ok && p.reason === 'logged_out', 'prepare', p);
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'blocklist: confirm label at the first save position is refused', { mock: { blockSave1: true, blockDisk: true } }, async (t) => {
    const p = await fillAndPrepare(t, coupons(site)[0]);
    check(!p.ok && p.reason === 'unsafe_button' && p.step === 'open', 'prepare', p);
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'blocklist: confirm label on the confirm button is refused', { mock: { blockSave2: true, blockSave: true } }, async (t) => {
    const c = coupons(site)[0];
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    const r = await call(t, 'confirm', { name: c.name });
    check(!r.ok && r.reason === 'unsafe_button' && r.certain === true, 'confirm', r);
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'abort leaves no preview and saves nothing', {}, async (t) => {
    check((await fillAndPrepare(t, coupons(site)[0])).ok, 'prepare');
    check((await state(t)).view === 'preview', 'preview');
    check(same(await call(t, 'abort'), { ok: true }), 'abort');
    await checkNoPreview(t);
    check(same(await call(t, 'abort'), { ok: true }), 'abort again');
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'abort while preparing', {}, async (t) => {
    const c = coupons(site)[0];
    check((await fill(t, c)).ok, 'fill');
    const [p, a] = await t.page.evaluate((args) => Promise.all([window.__totoplan.autosave.prepare(args), window.__totoplan.autosave.abort()]), prepArgs(c));
    check(a.ok && !p.ok && p.reason === 'user_stop', 'answers', [p, a]);
    await checkNoPreview(t);
    check(t.server.saveRequests === 0, 'no save');
  });

  const unknown = site === 'nesine' ? { noIsLogin: true } : { noNuxtAuth: true, noUserBlock: true };
  scenario(site, 'login unknown: prepare and confirm work', { mock: unknown }, async (t) => {
    check((await state(t)).login === 'unknown', 'unknown');
    const c = coupons(site)[0];
    await saveOne(t, c);
    checkStored(t, [c]);
  });

  const controls = site === 'nesine'
    ? { open: '[data-test-id="actions"] button[title="Kaydet"]', save: '[data-test-id="actions"] button[title="Kaydet"]' }
    : { open: '.actionsFooter .btn-delete.ml-5', save: '#SporTototSave [data-do="save"]' };
  scenario(site, 'blocklist: a confirm label or play class on or around a save control', {}, async (t) => {
    const c = coupons(site)[0];
    for (const how of TRAPS) {
      await load(t);
      await trap(t, controls.open, how);
      const p = await fillAndPrepare(t, c);
      check(!p.ok && p.reason === 'unsafe_button' && p.step === 'open', 'prepare, ' + how, p);
      await load(t);
      check((await fillAndPrepare(t, c)).ok, 'prepare');
      await trap(t, controls.save, how);
      const r = await call(t, 'confirm', { name: c.name });
      check(!r.ok && r.reason === 'unsafe_button' && r.certain === true, 'confirm, ' + how, r);
    }
    check(t.server.saveRequests === 0, 'no save');
  });

  scenario(site, 'diag hides every digit', {}, async (t) => {
    check((await fillAndPrepare(t, coupons(site)[0])).ok, 'prepare');
    const d = await call(t, 'diag');
    check(d.ok && d.text.startsWith(site + '-#') && !/\d/.test(d.text) && d.text.includes('view=preview'), 'diag', d);
    check(!d.text.includes('Bakiye'), 'no header in diag', d);
  });
}

// ---- Nesine only ----
scenario('nesine', 'dialog on calculate: its text comes back', { server: { calculate: 'Program satışa kapalıdır.' } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('nesine')[0]);
  check(!p.ok && p.reason === 'dealer_message' && p.step === 'open' && p.message.includes('Program satışa kapalıdır.'), 'prepare', p);
  check(t.server.saveRequests === 0, 'no save');
});
scenario('nesine', 'fallback error text: not certain', { server: { save: 'generic' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', false,
    'İşleminiz gerçekleştirilemedi. Lütfen daha sonra tekrar deneyiniz.');
});
scenario('nesine', 'a text that only speaks of an error: not certain', { server: { save: 'error text' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', false, 'Bir hata oluştu.');
});
const LIMIT_TEXT = 'Günlük kayıt sınırına ulaştınız.';
scenario('nesine', 'refusal: certain, the text without the button label', { server: { save: 'refuse' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, LIMIT_TEXT);
});

// A window that has nothing to do with the save.
const campaign = (t) => t.page.evaluate(() => dialog('Hoş geldin bonusunu kaçırma!'));
const held = { server: { save: 'held' }, clock: true };
// Press, then the campaign window 0.6 s later, then the answer after ms more.
async function pressWithCampaign(t, ms, how) {
  const p = await press(t, coupons('nesine')[0]);
  await wait(t, 600);
  await campaign(t);
  await wait(t, ms);
  await stillWaiting(t, p);
  t.server.release(how);
  return p.answer;
}
scenario('nesine', 'campaign window stays, the save takes 9 s: saved once', held, async (t) => {
  const r = await pressWithCampaign(t, 9000, 'ok');
  check(r.ok && r.certain === true, 'confirm', r);
  checkStored(t, [coupons('nesine')[0]]);
});
scenario('nesine', 'campaign window, then the answer is lost: not certain', held, async (t) => {
  checkAnswer(await pressWithCampaign(t, 3000, 'lost'), 'dealer_message', false,
    'İşleminiz gerçekleştirilemedi. Lütfen daha sonra tekrar deneyiniz.');
});
scenario('nesine', 'campaign window, then a refusal: certain, with the dealer\'s own text', held, async (t) => {
  checkAnswer(await pressWithCampaign(t, 3000, 'refuse'), 'dealer_message', true, LIMIT_TEXT);
});
scenario('nesine', 'campaign window, the request ends without a word: not certain', held, async (t) => {
  checkAnswer(await pressWithCampaign(t, 3000, 'quiet'), 'timeout', false, undefined);
});
scenario('nesine', 'an error window during the save, then a refusal: not certain', held, async (t) => {
  const p = await press(t, coupons('nesine')[0]);
  await t.page.evaluate(() => dialog('Bir hata oluştu.'));
  await wait(t, 3000);
  t.server.release('refuse');
  const r = await p.answer;
  check(!r.ok && r.certain === false, 'confirm', r);
});
scenario('nesine', 'the refusal comes with the form instead of the preview: not certain', { server: { save: 'refuse on the form' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', false, LIMIT_TEXT);
});
scenario('nesine', 'save button never disabled, then a dialog: not certain', { mock: { neverDisable: true }, server: { save: 'refuse' }, clock: true }, async (t) => {
  const p = await press(t, coupons('nesine')[0]);
  await wait(t, 5000);
  await stillWaiting(t, p);
  await wait(t, 26000);
  checkAnswer(await p.answer, 'dealer_message', false, LIMIT_TEXT);
});
scenario('nesine', 'a request too short to be seen by looking: the refusal is certain', { mock: { quickRefusal: LIMIT_TEXT } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, LIMIT_TEXT);
});
scenario('nesine', 'a dialog with a title and two lines: quoted with spaces between them',
  { mock: { dialogTitle: 'Uyarı', quickRefusal: 'Kayıt yapılamadı.\nLütfen daha sonra tekrar deneyiniz.' } }, async (t) => {
    const c = coupons('nesine')[0];
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true,
      'Uyarı Kayıt yapılamadı. Lütfen daha sonra tekrar deneyiniz.');
  });
scenario('nesine', 'a dialog that is only a button: the whole text is quoted', { mock: { quickRefusal: ' ' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, 'Tamam');
});
scenario('nesine', 'a dialog that tells of a saved coupon while the preview stays: not certain', {}, async (t) => {
  const c = coupons('nesine')[0];
  for (const [text, certain] of [['Kuponunuz kaydedildi.', false], ['Bu isimde bir kupon daha önce kaydedilmiştir.', false],
    ['Kuponunuz kaydedilemedi.', true], ['Kupon kaydedilmedi.', true]]) {
    check((await fillAndPrepare(t, c)).ok, 'prepare');
    await t.page.evaluate((x) => { mock.quickRefusal = x; }, text);
    checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', certain, text);
    await load(t);
  }
});
scenario('nesine', 'the answer shows 0.4 s after the button is enabled again: still read', { mock: { answerLate: 400 }, server: { save: 'refuse' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, LIMIT_TEXT);
});
scenario('nesine', 'the page draws new save buttons: the refusal is certain', { mock: { redrawSave: true }, server: { save: 'refuse' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, LIMIT_TEXT);
});

// The campaign window opens while the page calculates.
async function prepareWithCampaign(t) {
  const c = coupons('nesine')[0];
  check((await fill(t, c)).ok, 'fill');
  const p = { done: false };
  p.answer = call(t, 'prepare', prepArgs(c)).finally(() => { p.done = true; });
  await wait(t, 500);
  await campaign(t);
  await wait(t, 3000);
  await stillWaiting(t, p);
  return p;
}
scenario('nesine', 'campaign window during the calculation: the preview comes, goes on', { server: { calculate: 'held' }, clock: true }, async (t) => {
  const p = await prepareWithCampaign(t);
  t.server.release();
  const r = await p.answer;
  check(r.ok && r.step === 'name', 'prepare', r);
});
scenario('nesine', 'campaign window and no preview: its text at the limit', { server: { calculate: 'held' }, clock: true }, async (t) => {
  const p = await prepareWithCampaign(t);
  await wait(t, 23000);
  const r = await p.answer;
  check(!r.ok && r.step === 'open' && r.reason === 'dealer_message' && r.message === 'Hoş geldin bonusunu kaçırma!', 'prepare', r);
});
scenario('nesine', 'abort while the page calculates: its answer still opens the preview, so the app is told to load anew',
  { server: { calculate: 'held' } }, async (t) => {
    const c = coupons('nesine')[0];
    check((await fill(t, c)).ok, 'fill');
    const pending = call(t, 'prepare', prepArgs(c));
    await t.page.waitForFunction(() => document.querySelector('[data-test-id="actions"] button[title="Kaydet"]').disabled);
    check(same(await call(t, 'abort'), { ok: true, reload: true }), 'abort');
    const r = await pending;
    check(!r.ok && r.reason === 'user_stop', 'prepare', r);
    t.server.release();
    await t.page.waitForSelector('#couponName');
    check(same(await call(t, 'abort'), { ok: true }), 'abort again');
    await checkNoPreview(t);
    check(t.server.saveRequests === 0, 'no save');
  });
scenario('nesine', 'login lost while the page calculates', { server: { calculate: 'held' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fill(t, c)).ok, 'fill');
  const pending = call(t, 'prepare', prepArgs(c));
  await t.page.evaluate(() => { window.__mock.loggedIn = false; });
  const r = await pending;
  check(!r.ok && r.step === 'open' && r.reason === 'logged_out', 'prepare', r);
});
scenario('nesine', 'play mode preview: nothing pressed, no name typed', { mock: { playPreview: true } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('nesine')[0]);
  check(!p.ok && p.reason === 'unsafe_page' && p.step === 'open', 'prepare', p);
  check(await t.page.inputValue('#couponName') === '', 'no name');
});
scenario('nesine', 'Onayla appears next to the name: confirm presses nothing', {}, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  await t.page.evaluate(() => {
    document.querySelector('[data-test-id="actions"]').insertAdjacentHTML('beforeend', '<button type="button" title="Onayla">Onayla</button>');
  });
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'unsafe_page', true, undefined);
  check(t.server.saveRequests === 0, 'no save');
});
scenario('nesine', 'page says played: unexpected, not certain', { server: { save: 'played' } }, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  const r = await call(t, 'confirm', { name: c.name });
  check(!r.ok && r.reason === 'unexpected_page' && r.certain === false, 'confirm', r);
});
scenario('nesine', 'other price in the preview: refused', { mock: { previewPriceExtra: 10 } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('nesine')[0]);
  check(!p.ok && p.reason === 'price_mismatch', 'prepare', p);
});
scenario('nesine', 'name longer than the field: refused', {}, async (t) => {
  const c = { ...coupons('nesine')[0], name: 'Toto Plan Kupon 123456' };
  const p = await fillAndPrepare(t, c);
  check(!p.ok && p.reason === 'name_too_long' && p.step === 'name', 'prepare', p);
});
scenario('nesine', 'no IsLogin: header buttons mean logged out', { mock: { loggedIn: false, noIsLogin: true } }, async (t) => {
  check((await state(t)).login === 'out', 'out');
  await t.page.evaluate(() => document.querySelector('[data-test-id="Login"]').remove());
  check((await state(t)).login === 'unknown', 'unknown');
});
scenario('nesine', 'the mock is strict: input events count, play clicks are recorded', {}, async (t) => {
  const c = coupons('nesine')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  // A value set on the element itself is not seen by the component, so the save is refused for the empty name.
  await t.page.evaluate(() => {
    const i = document.getElementById('couponName');
    window.__kept = i.value;
    i.value = 'x';
    i.dispatchEvent(new Event('input', { bubbles: true }));
    i.value = window.__kept;
  });
  check((await call(t, 'confirm', { name: c.name })).ok, 'confirm keeps the name typed by the script');
  checkStored(t, [c]);
  await load(t);
  await t.page.click('button[title="Hemen Oyna"]');
  await t.page.waitForTimeout(100);
  check(t.server.playClicks === 1, 'the play click was recorded', t.server.playClicks);
  t.server.playClicks = 0;
  await load(t);
});

// ---- Misli only ----
scenario('misli', 'silent failure (success false): the answer tells', { server: { save: 'silent' } }, async (t) => {
  const c = coupons('misli')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  const r = await call(t, 'confirm', { name: c.name });
  check(!r.ok && r.reason === 'dealer_message' && r.certain === true && r.message === 'Kayıt yapılamadı.', 'confirm', r);
  check(t.server.saveRequests === 1, 'one save request', t.server.saveRequests);
  await call(t, 'abort');
  await checkNoPreview(t);
});
scenario('misli', 'refusal with the page\'s popup: certain', { server: { save: 'popup' } }, async (t) => {
  const c = coupons('misli')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  checkAnswer(await call(t, 'confirm', { name: c.name }), 'dealer_message', true, 'Sözleşme onayı gerekli.');
});
const otherPopup = (t) => t.page.evaluate(() => errorPopup('Beklenmedik bir hata oluştu.'));
const heldSave = { server: { save: 'held' }, clock: true };
// The answer comes once the sign has been there for 10 s, not earlier.
async function afterSign(t, p) {
  await wait(t, 8000);
  await stillWaiting(t, p);
  await wait(t, 3000);
  return p.answer;
}
scenario('misli', 'popup of another request, success later: saved once', heldSave, async (t) => {
  const c = coupons('misli')[0];
  const p = await press(t, c);
  await otherPopup(t);
  await wait(t, 5000);
  await stillWaiting(t, p);
  t.server.release('ok');
  const r = await p.answer;
  check(r.ok && r.certain === true, 'confirm', r);
  checkStored(t, [c]);
});
scenario('misli', 'popup and no answer: not certain', heldSave, async (t) => {
  const p = await press(t, coupons('misli')[0]);
  await otherPopup(t);
  checkAnswer(await afterSign(t, p), 'dealer_message', false, 'Beklenmedik bir hata oluştu.');
});
scenario('misli', 'popup without success false: not certain, the button label left out',
  { mock: { plainPopup: true }, server: { save: 'popup only' }, clock: true }, async (t) => {
    const p = await press(t, coupons('misli')[0]);
    checkAnswer(await afterSign(t, p), 'dealer_message', false, 'Oturum doğrulanamadı.');
  });
scenario('misli', 'login lost after the click: not certain', heldSave, async (t) => {
  const p = await press(t, coupons('misli')[0]);
  await t.page.evaluate(() => { window.$nuxt.$auth.loggedIn = false; });
  checkAnswer(await afterSign(t, p), 'logged_out', false, undefined);
});
scenario('misli', 'the request reaches the page\'s own limit: popup, not certain', { mock: { siteTimeout: 5000 }, server: { save: 'hang' }, clock: true }, async (t) => {
  const p = await press(t, coupons('misli')[0]);
  await wait(t, 17000);
  checkAnswer(await p.answer, 'dealer_message', false, 'Beklenmedik bir hata oluştu. Lütfen daha sonra tekrar deneyin.');
});
scenario('misli', 'network error: the page swallows it, timeout, not certain', { server: { save: 'network' }, clock: true }, async (t) => {
  const p = await press(t, coupons('misli')[0]);
  await wait(t, 31000);
  checkAnswer(await p.answer, 'timeout', false, undefined);
});
scenario('misli', 'a failed request that reaches the hook: network, not certain', { server: { save: 'unauthorized' } }, async (t) => {
  const c = coupons('misli')[0];
  check((await fillAndPrepare(t, c)).ok, 'prepare');
  const r = await call(t, 'confirm', { name: c.name });
  check(!r.ok && r.reason === 'network' && r.certain === false, 'confirm', r);
});
scenario('misli', 'login lost while the save dialog opens', { mock: { loseLoginOnDisk: true } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('misli')[0]);
  check(!p.ok && p.step === 'open' && p.reason === 'logged_out', 'prepare', p);
});
scenario('misli', 'popup while the save dialog opens: its text', { mock: { popupOnDisk: true } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('misli')[0]);
  check(!p.ok && p.step === 'open' && p.reason === 'dealer_message' && p.message === 'Bağlantı kurulamadı.', 'prepare', p);
});
scenario('misli', 'a window of the dealer opened after the fill: dialog, nothing touched', {}, async (t) => {
  const c = coupons('misli')[0];
  check((await fill(t, c)).ok, 'fill');
  await t.page.evaluate(() => modal('m-contract', '<h2>Sözleşme</h2>'));
  const p = await call(t, 'prepare', prepArgs(c));
  check(!p.ok && p.step === 'open' && p.reason === 'dialog', 'prepare', p);
  check(await t.page.evaluate(() => !window.__totoplanSave && !document.querySelector('.superTototMobileWrap.preview')), 'untouched');
});
scenario('misli', 'success without a success text: the answer tells, the form comes back', { server: { save: 'noText' } }, async (t) => {
  const list = coupons('misli').slice(0, 2);
  await saveAll(t, list);
  checkStored(t, list);
  const n = await call(t, 'next');
  check(n.ok && n.reload === false, 'next', n);
  await checkNoPreview(t);
});
scenario('misli', 'save dialog never loads: timeout', { mock: { lazyMisses: 99 } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('misli')[0]);
  check(!p.ok && p.reason === 'timeout' && p.step === 'open', 'prepare', p);
  await call(t, 'abort');
  await checkNoPreview(t);
});
scenario('misli', 'abort while waiting for the dialog: no further click, the preview is left', { mock: { lazyMisses: 99 } }, async (t) => {
  const c = coupons('misli')[0];
  check((await fill(t, c)).ok, 'fill');
  const [p, a] = await t.page.evaluate((args) => {
    const running = window.__totoplan.autosave.prepare(args);
    return new Promise((r) => setTimeout(r, 500)).then(() => Promise.all([running, window.__totoplan.autosave.abort()]));
  }, prepArgs(c));
  check(a.ok && !p.ok && p.reason === 'user_stop', 'answers', [p, a]);
  await checkNoPreview(t);
});
scenario('misli', 'other programme on the page: no preview', {}, async (t) => {
  const c = coupons('misli')[0];
  check((await fill(t, c)).ok, 'fill');
  const p = await call(t, 'prepare', { ...prepArgs(c), program_no: PROGRAM + 1 });
  check(!p.ok && p.reason === 'program_mismatch', 'prepare', p);
  await checkNoPreview(t);
});
scenario('misli', 'no Vue component: stop, the play button is not used', { mock: { breakLayout: 'vue' } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('misli')[0]);
  check(!p.ok && p.reason === 'page_changed_layout', 'prepare', p);
});
scenario('misli', 'without $nuxt.$auth the header blocks tell the login', { mock: { noNuxtAuth: true, loggedIn: false } }, async (t) => {
  check((await state(t)).login === 'out', 'out');
});
scenario('misli', 'desktop template: three coupons are saved', { mock: { desktop: true, lazyMisses: 1 } }, async (t) => {
  const list = coupons('misli');
  await saveAll(t, list);
  checkStored(t, list);
  const n = await call(t, 'next');
  check(n.ok && n.reload === false, 'next', n);
  await checkNoPreview(t);
});
scenario('misli', 'desktop template: abort leaves no preview', { mock: { desktop: true } }, async (t) => {
  check((await fillAndPrepare(t, coupons('misli')[0])).ok, 'prepare');
  await call(t, 'abort');
  await checkNoPreview(t);
});
scenario('misli', 'desktop template: blocklist at the save button', { mock: { desktop: true, blockDisk: true } }, async (t) => {
  const p = await fillAndPrepare(t, coupons('misli')[0]);
  check(!p.ok && p.reason === 'unsafe_button', 'prepare', p);
});

// ---- the user's own play ----
// Only the simulated user (Playwright) presses the dealers' play and confirm controls.
function playControls(t) {
  if (t.site === 'nesine') {
    return { first: '[data-test-id="actions"] button[title="Hemen Oyna"]', confirm: '[data-test-id="actions"] button[title="Onayla"]' };
  }
  const both = t.desktop ? '.STPlayBtn' : '.actionsFooter .btn-play';
  return { first: both, confirm: both };
}
async function userPlayClick(t, which) {
  t.userClicks++;
  await t.page.click(playControls(t)[which]);
}
async function toPreview(t) {
  await userPlayClick(t, 'first');
  await t.page.waitForSelector(t.site === 'nesine' ? '[data-test-id="actions"] button[title="Onayla"]'
    : '.superTototMobileWrap.preview, .STBtnWrap button.save-btn');
}
const confirmPlay = (t) => userPlayClick(t, 'confirm');
// The window or view that tells the user what came of a play.
const playEnd = (t) => t.page.waitForSelector(t.site === 'nesine' ? '#sportoto-snapshot .result, .x9f2' : '#mSportoto');
const closeWindow = (t) => t.page.click(t.site === 'nesine' ? '.x9f2 button' : '#mSportoto .m-close');
async function confirmAndSee(t) {
  await confirmPlay(t);
  await playEnd(t);
}

async function armedFill(t, c) {
  const f = await fill(t, c);
  check(f.ok, 'fill', f);
  const w = await call(t, 'watch');
  check(same(w, { ok: true }), 'watch', w);
}
function checkPlay(s, armed, outcome, message = null) {
  check(s.armed === armed && s.outcome === outcome && s.message === message, 'play state', s);
}
async function expectState(t, armed, outcome, message = null) {
  checkPlay(await state(t), armed, outcome, message);
}
// Like the app, asks until the outcome is there.
async function untilOutcome(t, outcome) {
  let s;
  for (let i = 0; i < 200; i++) {
    s = await state(t);
    if (s.outcome === outcome) return s;
    await new Promise((r) => setTimeout(r, 25));
  }
  check(false, 'no outcome ' + outcome, s);
}
const scriptClicks = (t) => t.page.evaluate(() => window.__mock.scriptClicks);
const goTo = (t, path) => t.page.evaluate((p) => history.pushState({}, '', p), path);
const refusedWatch = async (t, reason) => {
  const w = await call(t, 'watch');
  check(same(w, { ok: false, reason }), 'watch refused: ' + reason, w);
  await expectStateUnarmed(t);
};
async function expectStateUnarmed(t) {
  const s = await state(t);
  check(s.armed === false, 'not armed', s);
}
// Puts an element with these words on the page, wrapped as asked, and gives back a way to take it off.
const put = (t, html, at = 'body') => t.page.evaluate(([h, a]) => {
  const d = document.createElement('div');
  d.className = 'put';
  d.innerHTML = h;
  document.querySelector(a).appendChild(d);
}, [html, at]);
const takeOff = (t) => t.page.evaluate(() => document.querySelectorAll('.put').forEach((e) => e.remove()));

const NESINE_CHECK = 'Beklenmeyen bir hata oluştu. Kuponlarım bölümünden kuponunuzun oynanıp oynanmadığını kontrol ediniz.';
const NESINE_GHOST = ("Kuponunuz oynanmak üzere Spor Toto Merkezi Bahis Sistemi'ne gönderilmiş ancak henüz cevap alınamamıştır. " +
  'Bir süre sonra Hesabım > Kuponlarım bölümünden kuponunuzun oynanmadığını kontrol ediniz. Kuponunuz oynanmadığı taktirde ' +
  'kupon tutarı bakiyenize yansıtılacaktır.').slice(0, 200);

for (const [site, mock, label] of [['nesine', {}, ''], ['misli', {}, ''], ['misli', { desktop: true }, 'desktop template: ']]) {
  const play = (name, opts, run) => scenario(site, label + name, { ...opts, mock: { ...mock, ...opts.mock } }, run);

  play('play: filled, watched, confirmed by the user: played; the script clicks and sends nothing', {}, async (t) => {
    check((await fill(t, coupons(site)[0])).ok, 'fill');
    const sent = [];
    const note = (r) => sent.push(r.url());
    t.page.on('request', note);
    const clicks = await scriptClicks(t);
    check(same(await call(t, 'watch'), { ok: true }), 'watch');
    await expectState(t, true, null);
    check((await state(t)).view === 'form', 'view');
    check(sent.length === 0, 'watch and state send nothing', sent);
    t.page.off('request', note);
    await toPreview(t);
    await expectState(t, true, null);
    check((await state(t)).view === 'preview', 'preview in between');
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    await expectState(t, true, 'played');
    check((await state(t)).view === (site === 'nesine' ? 'other' : 'dialog'), 'view of the result');
    check(await scriptClicks(t) === clicks, 'no script click');
    check((await call(t, 'diag')).text.includes('armed=y outcome=played'), 'diag');
    if (site === 'misli') {
      await closeWindow(t);
      await expectState(t, true, 'played');
    }
    check(t.server.playRequests === 1 && t.server.saveRequests === 0, 'one play, no save', t.server);
  });

  play('play: refused, then played on a second try', { server: { play: 'refuse' } }, async (t) => {
    await armedFill(t, coupons(site)[0]);
    await toPreview(t);
    await confirmAndSee(t);
    await expectState(t, true, null);
    await closeWindow(t);
    await expectState(t, true, null);
    check((await state(t)).view === 'preview', 'the preview stays');
    t.server.play = 'played';
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    check(t.server.playRequests === 2, 'two play requests', t.server.playRequests);
  });

  // [the server's way, the outcome, the dealer's text]
  const answers = site === 'nesine'
    ? [['ghost', 'unknown', NESINE_GHOST], ['check', 'unknown', NESINE_CHECK], ['500', 'unknown', NESINE_CHECK],
      ['lost', 'unknown', NESINE_CHECK], ['400', 'unknown', NESINE_CHECK], ['400 body', 'unknown', NESINE_CHECK], ['refuse', null, null]]
    : [['500', 'unknown', null], ['408', 'unknown', null], ['lost', 'unknown', null], ['odd', 'unknown', null],
      ['refuse', null, null], ['400', null, null], ['400 body', null, null], ['500 refuse', null, null], ['unauthorized', null, null]];
  play('play: what each answer tells', {}, async (t) => {
    for (const [how, outcome, message] of answers) {
      await load(t);
      t.server.play = how;
      await armedFill(t, coupons(site)[0]);
      await toPreview(t);
      await confirmPlay(t);
      // An answer of 401 ends the login in the real page; here only the window is missing then.
      await playEnd(t);
      const s = await state(t);
      check(s.armed === true && s.outcome === outcome && s.message === message, 'answer ' + how, s);
    }
  });

  play('play: unknown stays after a refusal and can still become played', { server: { play: site === 'nesine' ? 'check' : '500' } }, async (t) => {
    const text = site === 'nesine' ? NESINE_CHECK : null;
    await armedFill(t, coupons(site)[0]);
    await toPreview(t);
    await confirmAndSee(t);
    await expectState(t, true, 'unknown', text);
    await closeWindow(t);
    await expectState(t, true, 'unknown', text);
    t.server.play = 'refuse';
    await confirmAndSee(t);
    await expectState(t, true, 'unknown', text);
    await closeWindow(t);
    t.server.play = 'played';
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    await expectState(t, true, 'played');
  });

  play('play: an unknown outcome is not lost to a refusal that comes before the app asks',
    { server: { play: site === 'nesine' ? 'check' : '500' } }, async (t) => {
      await armedFill(t, coupons(site)[0]);
      await toPreview(t);
      await confirmAndSee(t);
      // Nesine tells it in the page only: the app has to have seen it.
      if (site === 'nesine') await expectState(t, true, 'unknown', NESINE_CHECK);
      await closeWindow(t);
      t.server.play = 'refuse';
      await confirmAndSee(t);
      await expectState(t, true, 'unknown', site === 'nesine' ? NESINE_CHECK : null);
    });

  play('play: a reload ends the watch; the second coupon is watched anew', {}, async (t) => {
    const list = coupons(site);
    await armedFill(t, list[0]);
    await toPreview(t);
    await load(t);
    await expectState(t, false, null);
    await armedFill(t, list[0]);
    await toPreview(t);
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    await load(t);
    await expectState(t, false, null);
    await armedFill(t, list[1]);
    await expectState(t, true, null);
    await toPreview(t);
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    check(t.server.playRequests === 2, 'two play requests', t.server.playRequests);
  });

  play('play: a result without watch is reported, not armed', {}, async (t) => {
    check((await fill(t, coupons(site)[0])).ok, 'fill');
    await expectState(t, false, null);
    await toPreview(t);
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    await expectState(t, false, 'played');
  });

  play('play: another path inside the page ends the watch', {}, async (t) => {
    const [form, other] = site === 'nesine' ? ['/sportoto', '/sportoto/mac-sonuclari'] : ['/spor-toto', '/spor-toto/mac-sonuclari'];
    await armedFill(t, coupons(site)[0]);
    await goTo(t, other);
    await expectState(t, false, null);
    await goTo(t, form);
    await expectState(t, false, null);
    // Words of a played coupon on the other path are not about this play.
    check(same(await call(t, 'watch'), { ok: true }), 'watch again');
    await goTo(t, other);
    const words = '<h3>Kuponunuz oynanmıştır.</h3>';
    if (site === 'nesine') await put(t, words, '#sportoto-snapshot');
    else await t.page.evaluate(() => { result.success = true; showResultWindow(); });
    await expectState(t, false, 'played');
    await takeOff(t);
    if (site === 'misli') await closeWindow(t);
    await goTo(t, form);
    // A play that is known stays known when the user goes elsewhere.
    check(same(await call(t, 'watch'), { ok: true }), 'watch a third time');
    await toPreview(t);
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    await goTo(t, other);
    await expectState(t, true, 'played');
  });

  play('play: watch is refused when logged out, without the form and while another runs', {}, async (t) => {
    const c = coupons(site)[0];
    check((await fill(t, c)).ok, 'fill');
    const both = await t.page.evaluate(() => Promise.all([window.__totoplan.autosave.watch(), window.__totoplan.autosave.watch()]));
    check(same(both, [{ ok: true }, { ok: false, reason: 'busy' }]), 'one at a time', both);
    await t.page.evaluate(() => { window.__mock.loggedIn = false; if (window.$nuxt) window.$nuxt.$auth.loggedIn = false; });
    await refusedWatch(t, 'logged_out');
    await load(t);
    await armedFill(t, c);
    await toPreview(t);
    await refusedWatch(t, 'form_not_found');
    await load(t);
    await t.page.evaluate(() => { (document.getElementById('sportoto-snapshot') || document.getElementById('app')).innerHTML = ''; });
    await refusedWatch(t, 'form_not_found');
  });

  if (site === 'nesine') {
    play('play: watch is refused while an old result or question still shows', {}, async (t) => {
      check((await fill(t, coupons(site)[0])).ok, 'fill');
      await put(t, '<h3>Kuponunuz oynanmıştır.</h3>', '#sportoto-snapshot');
      await refusedWatch(t, 'unexpected_page');
      await takeOff(t);
      await t.page.evaluate((x) => dialog(x), NESINE_CHECK);
      await refusedWatch(t, 'unexpected_page');
      await closeWindow(t);
      check(same(await call(t, 'watch'), { ok: true }), 'watch');
    });

    play('play: the page moves to the played coupons: the new document knows nothing', { server: { play: 'redirect' } }, async (t) => {
      await armedFill(t, coupons(site)[0]);
      await toPreview(t);
      await Promise.all([t.page.waitForURL('**/kuponlarim/sportoto'), confirmPlay(t)]);
      await inject(t);
      await expectState(t, false, null);
    });

    play('play: once played, a later question in the page does not take it back', {}, async (t) => {
      await armedFill(t, coupons(site)[0]);
      await toPreview(t);
      await confirmAndSee(t);
      await untilOutcome(t, 'played');
      await t.page.evaluate((x) => { document.querySelector('#sportoto-snapshot').innerHTML = ''; dialog(x); }, NESINE_CHECK);
      await expectState(t, true, 'played');
    });

    play('play: only the page\'s own words, visible, count', {}, async (t) => {
      await armedFill(t, coupons(site)[0]);
      for (const html of [
        '<h3>Kuponunuzun oynanıp oynanmadığını kontrol ediniz.</h3>',
        '<div class="modal" style="display:none">Kuponunuzun oynanıp oynanmadığını kontrol ediniz.</div>',
      ]) {
        await put(t, html);
        await expectState(t, true, null);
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
        await expectState(t, true, null);
        await takeOff(t);
      }
      await put(t, '<h2>KUPONUNUZ OYNANMIŞTIR.</h2>', '#sportoto-snapshot');
      await expectState(t, true, 'played');
    });

    play('play: a coupon of the other game, played from the basket on the same page, counts for nothing', {}, async (t) => {
      const basket = '<div id="nsn-basketCoupon"><div class="played"><h3>Kuponunuz Oynanmıştır</h3><p>Bol şanslar.</p></div></div>';
      check((await fill(t, coupons(site)[0])).ok, 'fill');
      await put(t, basket);
      check(same(await call(t, 'watch'), { ok: true }), 'watch beside the other result');
      await expectState(t, true, null);
      await takeOff(t);
      await expectState(t, true, null);
      await toPreview(t);
      await put(t, basket);
      await expectState(t, true, null);
      check((await state(t)).view === 'preview', 'the coupon still waits for the user');
      check(t.server.playRequests === 0, 'nothing of ours was played', t.server);
      // Our own play counts beside it.
      await confirmAndSee(t);
      await untilOutcome(t, 'played');
    });
  } else {
    play('play: watch is refused while a window of the dealer is open, an old result too', {}, async (t) => {
      check((await fill(t, coupons(site)[0])).ok, 'fill');
      await t.page.evaluate(() => { result.success = true; showResultWindow(); });
      await refusedWatch(t, 'dialog');
      await closeWindow(t);
      await t.page.evaluate(() => modal('m-contract', '<h2>Sözleşme</h2>'));
      await refusedWatch(t, 'dialog');
    });

    play('play: only the page\'s own words, visible, in its result window count', {}, async (t) => {
      await armedFill(t, coupons(site)[0]);
      // The error window holds the success words too, hidden.
      await t.page.evaluate(() => { result.error = ['Kuponunuz oynanmadı.']; showResultWindow(); });
      await expectState(t, true, null);
      await closeWindow(t);
      await put(t, '<h3>Kuponunuz başarıyla oynanmıştır.</h3>');
      await expectState(t, true, null);
      await takeOff(t);
      await t.page.evaluate(() => { result.success = true; showResultWindow(); });
      const words = (text) => t.page.evaluate((x) => { document.querySelector('#mSportoto .successMsg').textContent = x; }, text);
      for (const text of ['Kuponunuz oynanmadı.', 'Kuponunuz başarıyla oynanmadı.', 'Kuponunuz oynanmak üzere gönderildi.',
        'Kuponunuzun oynanıp oynanmadığını kontrol ediniz.']) {
        await words(text);
        await expectState(t, true, null);
      }
      await words('Kuponunuz başarıyla oynanmıştır.');
      for (const [where, style] of [['#mSportoto', 'display:none'], ['#mSportoto', 'visibility:hidden'],
        ['#mSportoto .successWrapper', 'display:none']]) {
        const before = await t.page.evaluate(([w, x]) => {
          const e = document.querySelector(w);
          const old = e.getAttribute('style') || '';
          e.setAttribute('style', x);
          return old;
        }, [where, style]);
        await expectState(t, true, null);
        await t.page.evaluate(([w, x]) => document.querySelector(w).setAttribute('style', x), [where, before]);
      }
      await expectState(t, true, 'played');
    });

    play('play: the request reaches the page\'s own limit: unknown, with what the error window says',
      { mock: { siteTimeout: 1000 }, server: { play: 'hang' } }, async (t) => {
        const text = 'Beklenmedik bir hata oluştu. Lütfen daha sonra tekrar deneyin.';
        await armedFill(t, coupons(site)[0]);
        await toPreview(t);
        await confirmAndSee(t);
        await expectState(t, true, 'unknown', text);
      });

    play('play: the page\'s own answer alone tells of a success; the next watch forgets it', { mock: { noResultWindow: true } }, async (t) => {
      const list = coupons(site);
      await armedFill(t, list[0]);
      await toPreview(t);
      await confirmPlay(t);
      await untilOutcome(t, 'played');
      await expectState(t, true, 'played');
      await armedFill(t, list[1]);
      await expectState(t, true, null);
      // Known from the answer even when the user has gone on before the app asks.
      await toPreview(t);
      await confirmPlay(t);
      await t.page.waitForFunction(() => !document.querySelector('.superTototMobileWrap.preview, .save-btn'));
      await goTo(t, '/spor-toto/kuponlarim');
      await expectState(t, true, 'played');
    });

    play('play: an answer from before watch does not count', { mock: { noResultWindow: true } }, async (t) => {
      const list = coupons(site);
      await armedFill(t, list[0]);
      await toPreview(t);
      await load(t);
      await armedFill(t, list[0]);
      await t.page.evaluate(() => window.$nuxt.$axios.$post('sportoto/purchase', {}));
      await expectState(t, true, 'played');
      await load(t);
      await armedFill(t, list[0]);
      await t.page.evaluate(() => window.$nuxt.$axios.$post('sportoto/purchase', {}));
      check(same(await call(t, 'watch'), { ok: true }), 'watch again');
      await expectState(t, true, null);
    });

    play('play: a page whose interceptors cannot be listed: a success is still read', { mock: { noResultWindow: true, noHandlerList: true } }, async (t) => {
      await armedFill(t, coupons(site)[0]);
      await toPreview(t);
      await confirmPlay(t);
      await untilOutcome(t, 'played');
    });

    play('play: each request has its own answer', { server: { save: 'held' } }, async (t) => {
      const list = coupons(site);
      await armedFill(t, list[0]);
      const p = await press(t, list[0]);
      await expectState(t, true, null);
      await t.page.evaluate(() => window.$nuxt.$axios.$post('sportoto/purchase', {}));
      // Longer than the save takes to look for its answer again.
      await t.page.waitForTimeout(700);
      await stillWaiting(t, p);
      await expectState(t, true, 'played');
      t.server.release('silent');
      checkAnswer(await p.answer, 'dealer_message', true, 'Kayıt yapılamadı.');
    });
  }

  play('play: a save after a watch and a watch after a save in one document', {}, async (t) => {
    const list = coupons(site);
    const formAgain = async () => {
      if (site === 'nesine') await t.page.evaluate(() => showForm());
      else await further(t);
    };
    await armedFill(t, list[0]);
    await saveOne(t, list[0]);
    await expectState(t, true, null);
    await formAgain();
    await armedFill(t, list[1]);
    await expectState(t, true, null);
    await toPreview(t);
    await confirmAndSee(t);
    await untilOutcome(t, 'played');
    if (site === 'misli') await closeWindow(t);
    else await t.page.evaluate(() => showForm());
    await saveOne(t, list[2]);
    checkStored(t, [list[0], list[2]]);
    check(t.server.playRequests === 1, 'one play request', t.server.playRequests);
  });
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
      const inPage = await t.page.evaluate(() => (window.__mock && window.__mock.playClicks) || []);
      check(inPage.length <= t.userClicks && t.server.playClicks === t.userClicks, 'play clicks', [inPage, t.server.playClicks, t.userClicks]);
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
