  // ---- Misli ----
  // The page serves two templates by layout width (the meta viewport is device-width, so a phone always gets the phone one).
  // Desktop table: #sporToto tbody.couponWrapper tr.couponItem > td[data-column=9..23] input[type=checkbox]; block A = 9-11,
  // B = 12-14, ... E = 21-23. The inputs have no ids. input.click() registers. Footer: span.STCouponValue "Kolon Adedi:" etc.
  // Phone template: tabs .bodys .head ul > li.tabItem (A..E Kolonu, selected one has class active), rows .body .list ul.listInner > li
  // (15), each with div.bets > div.item x3 in the order 1, X, 2. A selected sign is div.item.active (no input, no aria state).
  // Footer: .colomCount small (columns), .coupon small (price), .footers .actionsBody .selectWrap select (multiplier).
  // Tabs keep their own selections (checked live). The trash button .btn-delete clears only the visible tab, so clear() does not use it.
  // Which template is in use is decided by the DOM: table rows present = desktop. data-v-* attributes are build hashes, never selected.
  var BLOCKS = 5;
  var progCache = null;

  function rowsEl() { return all('#sporToto tbody.couponWrapper tr.couponItem'); }
  function cell(row, b, s) { return row.querySelector('td[data-column="' + (9 + b * 3 + s) + '"] input[type="checkbox"]'); }

  // ---- phone template helpers ----
  function tabEls() { return all('.bodys .head ul li.tabItem'); }
  function listRows() { return all('.body .list ul.listInner > li'); }
  function itemsOf(row) { return all('div.bets div.item', row); }
  function isOn(item) { return item.classList.contains('active'); }
  function activeTabIdx() {
    var t = tabEls();
    for (var i = 0; i < t.length; i++) if (t[i].classList.contains('active')) return i;
    return -1;
  }
  function phoneFooter(sel) {
    var e = document.querySelector('.footers ' + sel + ' small');
    return e ? parseTl(txt(e)) : null;
  }

  function isDesktop() { return rowsEl().length > 0; }

  function probePhone() {
    var tabs = tabEls(), rows = listRows();
    if (tabs.length === 0 && rows.length === 0) return { ok: false, reason: 'form_not_found', rows: 0, blocks: 0 };
    if (rows.length !== ROWS) return { ok: false, reason: rows.length === 0 ? 'form_not_found' : 'layout_mismatch', rows: rows.length, blocks: tabs.length };
    if (tabs.length !== BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: tabs.length };
    for (var r = 0; r < rows.length; r++) {
      var it = itemsOf(rows[r]);
      if (it.length !== 3) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: tabs.length };
      var c0 = txt(it[0].querySelector('span')), c1 = txt(it[1].querySelector('span')).toUpperCase(), c2 = txt(it[2].querySelector('span'));
      if (c0 !== '1' || (c1 !== 'X' && c1 !== '0') || c2 !== '2') return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: tabs.length };
    }
    if (activeTabIdx() < 0) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: tabs.length };
    if (phoneFooter('.colomCount') == null || phoneFooter('.coupon') == null) return { ok: false, reason: 'price_not_found', rows: ROWS, blocks: tabs.length };
    return { ok: true, rows: ROWS, blocks: tabs.length };
  }

  function probe() {
    if (!isDesktop()) return probePhone();
    var rows = rowsEl();
    if (rows.length !== ROWS) return { ok: false, reason: 'layout_mismatch', rows: rows.length, blocks: 0 };
    var blocks = 0;
    for (var b = 0; b < BLOCKS + 1; b++) {
      var n = 0;
      for (var r = 0; r < rows.length; r++) for (var s = 0; s < 3; s++) if (cell(rows[r], b, s)) n++;
      if (n === 0) continue;
      if (n !== ROWS * 3) return { ok: false, reason: 'layout_mismatch', rows: n / 3, blocks: blocks };
      blocks++;
    }
    if (blocks !== BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: blocks };
    if (footerValue('Kolon Adedi') == null || footerValue('Kupon Tutarı') == null) return { ok: false, reason: 'price_not_found', rows: ROWS, blocks: blocks };
    return { ok: true, rows: ROWS, blocks: blocks };
  }

  // The footer has pairs: span.STCouponValue "Kolon Adedi:" followed by span.STCouponTotalAmount "8".
  function footerValue(label) {
    var labs = all('#sporToto .STCouponValue');
    for (var i = 0; i < labs.length; i++) {
      if (txt(labs[i]).indexOf(label) === 0) {
        var v = labs[i].parentElement && labs[i].parentElement.querySelector('.STCouponTotalAmount');
        if (v) return parseTl(txt(v));
      }
    }
    return null;
  }

  function programNo() {
    if (progCache != null) return Promise.resolve(progCache);
    return getJson('https://apivx.misli.com/api/web/v1/sportoto/active', 4000).then(function (j) {
      var n = j && j.data && j.data.draw && j.data.draw.drawNumber;
      progCache = n ? Number(n) : null;
      return progCache;
    });
  }

  function multiplier() {
    var sel = isDesktop() ? document.querySelector('#sporToto .STSelect select') : document.querySelector('.footers .actionsBody .selectWrap select');
    if (!sel) return Promise.resolve(null);
    if (sel.value === '1') return Promise.resolve(true);
    setSelectValue(sel, 1);
    return sleep(200).then(function () { return sel.value === '1'; });
  }

  // ---- desktop table ----
  function desktopChecked() { return all('#sporToto tbody.couponWrapper tr.couponItem input[type="checkbox"]:checked'); }

  function state(b, masks) {
    var rows = rowsEl();
    if (rows.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = signsOf(masks[r]);
      for (var s = 0; s < 3; s++) if (cell(rows[r], b, s).checked !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }

  function setBlockDesktop(b, masks) {
    var rows = rowsEl();
    if (rows.length !== ROWS) return Promise.resolve(false);
    for (var r = 0; r < ROWS; r++) {
      var want = signsOf(masks[r]);
      for (var s = 0; s < 3; s++) {
        var e = cell(rows[r], b, s);
        if (!e) return Promise.resolve(false);
        if (e.checked !== (want.indexOf(s) >= 0)) e.click();
      }
    }
    return waitFor(function () { return state(b, masks); }, 1500, 60).then(function (v) { return !!v; });
  }

  // ---- phone template ----
  // Selects tab b and waits until it is the active one and its 15 rows (3 items each) are there.
  function gotoTab(b) {
    var t = tabEls()[b];
    if (!t) return Promise.resolve(false);
    if (activeTabIdx() !== b) t.click();
    return waitFor(function () {
      if (activeTabIdx() !== b) return false;
      var rows = listRows();
      if (rows.length !== ROWS) return false;
      for (var r = 0; r < ROWS; r++) if (itemsOf(rows[r]).length !== 3) return false;
      return true;
    }, 3000, 50).then(function (ok) { return ok ? sleep(120).then(function () { return true; }) : false; });
  }

  // Makes the visible tab equal masks (null = empty): clicks every item whose active state differs from the wanted one.
  function applyPhone(masks) {
    var rows = listRows();
    if (rows.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = masks ? signsOf(masks[r]) : [], it = itemsOf(rows[r]);
      if (it.length !== 3) return false;
      for (var s = 0; s < 3; s++) if (isOn(it[s]) !== (want.indexOf(s) >= 0)) it[s].click();
    }
    return true;
  }
  function matchesPhone(masks) {
    var rows = listRows();
    if (rows.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = masks ? signsOf(masks[r]) : [], it = itemsOf(rows[r]);
      if (it.length !== 3) return false;
      for (var s = 0; s < 3; s++) if (isOn(it[s]) !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }

  function setBlockPhone(b, masks) {
    return gotoTab(b).then(function (ok) {
      if (!ok || !applyPhone(masks)) return false;
      return waitFor(function () { return activeTabIdx() === b && matchesPhone(masks); }, 1500, 60).then(function (v) { return !!v; });
    });
  }

  function clearPhone() {
    var k = 0;
    function next() {
      if (k >= BLOCKS) return gotoTab(0).then(function (ok) { return ok; });
      var cur = k++;
      return gotoTab(cur).then(function (ok) {
        if (!ok || !applyPhone(null)) return false;
        return waitFor(function () { return activeTabIdx() === cur && matchesPhone(null); }, 1500, 60).then(function (v) { return v ? next() : false; });
      });
    }
    return next().then(function (ok) {
      if (!ok) return false;
      // The footer total covers all tabs: with everything cleared it must read 0 columns (null = not readable, not checked).
      return waitFor(function () { var c = phoneFooter('.colomCount'); return c == null || c === 0; }, 1500, 60).then(function (v) { return !!v; });
    });
  }

  function clearAll() {
    if (!isDesktop()) return clearPhone();
    desktopChecked().forEach(function (e) { e.click(); });
    return sleep(100).then(function () { return desktopChecked().length === 0; });
  }

  function setBlock(b, masks) { return isDesktop() ? setBlockDesktop(b, masks) : setBlockPhone(b, masks); }

  function readBack() {
    if (isDesktop()) return { columns: footerValue('Kolon Adedi'), price: footerValue('Kupon Tutarı') };
    return { columns: phoneFooter('.colomCount'), price: phoneFooter('.coupon') };
  }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };

  // ---- Misli: the user's own play ----
  // The first press of the play button opens a preview, the second one buys. A window (#mSportoto) then tells the result, over
  // the form that the page has emptied. The answer to the page's own purchase request says it too.
  var PLAY_REQUEST = 'sportoto/purchase';
  var PLAYED = /başarıyla oynanmıştır/;
  var hooked = false;
  // How the purchases since watch() ended: 'played', 'refused' or 'unsure' (no answer that says no).
  var outcome = null, latest = null;

  // A later refusal does not take back a success or an open question.
  function notePlay(config, response, failed) {
    if (!config || String(config.url).indexOf(PLAY_REQUEST) < 0) return;
    var data = response && response.data, status = response && response.status, ok = data && data.success;
    latest = ok === false ? 'refused' : !failed ? (ok === true ? 'played' : 'unsure')
      : !response || status === 408 || status >= 500 ? 'unsure' : 'refused';
    if (latest === 'played' || !outcome || outcome === 'refused') outcome = latest;
  }

  // The page's own first handler swallows a failed request, so the purchase is also noted just before it. The handler
  // keeps its place and gets and gives what it did.
  function noteBeforePage(manager) {
    var list = manager.handlers, i = 0;
    if (!Array.isArray(list)) return;
    while (i < list.length && !list[i]) i++;
    var first = list[i];
    if (!first) return;
    list[i] = Object.assign({}, first, {
      fulfilled: function (res) {
        notePlay(res && res.config, res, false);
        return first.fulfilled ? first.fulfilled(res) : res;
      },
      rejected: function (err) {
        notePlay(err && err.config, err && err.response, true);
        return first.rejected ? first.rejected(err) : Promise.reject(err);
      }
    });
  }

  // Hears the answers that the page's own HTTP client gets, and passes every one on. It may not be there at first.
  function hookAnswers() {
    var client = window.$nuxt && window.$nuxt.$axios, manager = client && client.interceptors && client.interceptors.response;
    if (hooked || !manager) return;
    hooked = true;
    noteBeforePage(manager);
    manager.use(function (res) {
      notePlay(res && res.config, res, false);
      return res;
    }, function (err) {
      notePlay(err && err.config, err && err.response, true);
      return Promise.reject(err);
    });
  }

  function resultWindow() { var w = document.getElementById('mSportoto'); return w && visible(w) ? w : null; }
  // The window always holds both a success and an error part, one of them hidden.
  function resultPart(sel) { var w = resultWindow(); return w ? all(sel, w) : []; }

  // What the visible error window says, if anything.
  function errorWindowText() {
    var e = document.getElementById('errorHandlingPopup');
    if (e && visible(e)) return dialogText(e.querySelector('.errorMsg') || e);
    return resultPart('.errorWrapper .successMsg').filter(visible).map(txt).join(' ');
  }

  var PLAY = {
    path: '/spor-toto',
    view: function () {
      if (document.querySelector('.superTototMobileWrap.preview, #sporToto .STBtnWrap button.save-btn') || resultWindow()) return 'away';
      return probe().ok ? 'form' : 'wait';
    },
    columns: function () { return readBack().columns; },
    shown: function () { return saying(resultPart('.successWrapper'), PLAYED) ? { at: 'played' } : null; },
    answered: function () {
      if (outcome === 'played') return { at: 'played' };
      // The window speaks of the latest request: after a later one its words are not about the open question.
      return outcome === 'unsure' ? { at: 'unsure', text: latest === 'unsure' ? errorWindowText() : '' } : null;
    },
    forget: function () { outcome = latest = null; },
    listen: hookAnswers
  };
