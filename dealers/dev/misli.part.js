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

  // ---- Misli: automatic saving ----
  // A named save exists only in the page's preview ("Bilet Onay"), behind a disk icon that opens #SporTototSave. The
  // page's own way into the preview is the play button (span.btn-play, "Hemen Oyna" then "Onayla"), which this script
  // never clicks: it enters the preview through the page's own Vue component instead, or stops.
  var SAVE_REQUEST = 'create-saved-st-coupon';
  // The request of the page's own play, made by the user, and the words of its result window.
  var PLAY_REQUEST = 'sportoto/purchase';
  var PLAYED = /başarıyla oynanmıştır/;
  var COLUMN_NAMES = ['A', 'B', 'C', 'D', 'E'];

  function saveDialog() { var d = document.getElementById('SporTototSave'); return d && visible(d) ? d : null; }
  function successText() { var d = saveDialog(); return d ? d.querySelector('.succes-text') : null; }
  function couponNameInput() { var d = saveDialog(); return d ? d.querySelector('.input-container input') : null; }
  function errorPopup() { var d = document.getElementById('errorHandlingPopup'); return d && visible(d) ? d : null; }
  function loginDialog() { var d = document.getElementById('m-login'); return d && visible(d) ? d : null; }
  function otherModal() {
    return all('.v--modal-overlay').some(function (m) { return m.id !== 'SporTototSave' && visible(m); });
  }
  function inPreview() {
    return !!document.querySelector('.superTototMobileWrap.preview, #sporToto .STBtnWrap button.save-btn');
  }
  function diskButton() {
    var list = all('.superTototMobileWrap.preview .actionsFooter .btn-delete.ml-5, #sporToto .STBtnWrap button.save-btn').filter(visible);
    return list.length === 1 ? list[0] : null;
  }
  function dialogButton(labels) {
    var list = all('#SporTototSave .btnWrap > *').filter(function (e) { return labels.indexOf(txt(e)) >= 0; });
    return list.length === 1 ? list[0] : null;
  }

  function popupText(e) { return dialogText(e.querySelector('.errorMsg') || e); }

  // Only the server's answer to the save, or the success text, tells what became of it; null while neither is there.
  function saveOutcome() {
    var h = window.__totoplanSave && window.__totoplanSave.last;
    if ((h && h.success === true) || successText()) return { at: 'saved' };
    if (h && h.failed) return { at: 'network', text: h.message };
    return h && h.success === false ? { at: 'refused', text: h.message } : null;
  }
  // A lost login or an error popup can belong to another request of the page: a reason to stop waiting, not an answer.
  function troubleSign() {
    if (loginDialog() || loginState() === 'out') return { reason: 'logged_out' };
    var e = errorPopup();
    return e ? { reason: 'dealer_message', text: popupText(e) } : null;
  }
  var SIGN_WAIT_MS = 10000;

  // Only whether somebody is logged in: the page's flag, else which header block exists.
  function loginState() {
    var a = window.$nuxt && window.$nuxt.$auth;
    if (a && typeof a.loggedIn === 'boolean') return a.loggedIn ? 'in' : 'out';
    if (document.querySelector('.user .authenticateUser')) return 'in';
    return document.querySelector('.user .loginBtn.login') ? 'out' : 'unknown';
  }

  function viewState() {
    if (otherModal()) return 'dialog';
    if (successText()) return 'saved';
    if (inPreview()) return 'preview';
    return probe().ok ? 'form' : 'other';
  }

  function checkedSigns() {
    if (isDesktop()) return desktopChecked().length;
    var w = document.querySelector('.superTototMobileWrap'), v = w && w.__vue__ && w.__vue__.$parent;
    if (!v || !v.playingCoupons) return null;
    var n = 0;
    Object.keys(v.playingCoupons).forEach(function (col) {
      Object.values(v.playingCoupons[col].columnSelections || {}).forEach(function (row) { n += Object.values(row).filter(Boolean).length; });
    });
    return n;
  }

  // What the play request ended with: 'played', 'refused' or 'unknown' (no answer that says no). A later refusal does
  // not take back a success or an open question.
  function notePlay(config, response, failed) {
    try {
      if (!config || String(config.url).indexOf(PLAY_REQUEST) < 0) return;
      var data = response && response.data, status = response && response.status, ok = data && data.success;
      var how = ok === false ? 'refused' : !failed ? (ok === true ? 'played' : 'unknown')
        : !response || status === 408 || status >= 500 ? 'unknown' : 'refused';
      var h = window.__totoplanSave;
      h.latest = how;
      if (how === 'played' || !h.play || h.play === 'refused') h.play = how;
    } catch (e) { /* the page's own handling must not be disturbed */ }
  }

  // The page's own first handler swallows a failed request, so the play request is also noted just before it. The handler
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

  // Keeps what the server answered to a save (last) and to a play (play). Installed once per document, and only passes
  // every answer on.
  function hookAnswers() {
    if (window.__totoplanSave) return;
    var ax = window.$nuxt && window.$nuxt.$axios;
    if (!ax || !ax.interceptors || !ax.interceptors.response) return;
    function note(config, data, failed) {
      try {
        if (!config || String(config.url).indexOf(SAVE_REQUEST) < 0) return;
        var err = data && data.error && data.error[0];
        window.__totoplanSave.last = {
          success: data && typeof data.success === 'boolean' ? data.success : null,
          code: err && err.code ? String(err.code) : '',
          message: err && err.message ? String(err.message).replace(/\s+/g, ' ').slice(0, 200) : '',
          failed: failed
        };
      } catch (e) { /* the page's own handling must not be disturbed */ }
    }
    try {
      window.__totoplanSave = { last: null, play: null };
      noteBeforePage(ax.interceptors.response);
      ax.interceptors.response.use(
        function (res) {
          note(res && res.config, res && res.data, false);
          notePlay(res && res.config, res, false);
          return res;
        },
        function (err) {
          note(err && err.config, err && err.response && err.response.data, true);
          notePlay(err && err.config, err && err.response, true);
          return Promise.reject(err);
        });
    } catch (e) { delete window.__totoplanSave; }
  }

  // ---- the user's own play ----
  // The page shows the result in a window that always holds both a success and an error part, one of them hidden.
  function resultPart(sel) {
    var w = document.getElementById('mSportoto');
    return w && visible(w) ? all(sel, w) : [];
  }
  // What the visible error window says, if anything.
  function errorWindowText() {
    var e = errorPopup();
    if (e) return popupText(e);
    return resultPart('.errorWrapper .successMsg').filter(visible).map(txt).join(' ');
  }
  function playShown() { return saying(resultPart('.successWrapper'), PLAYED) ? { at: 'played' } : null; }
  function playAnswered() {
    var h = window.__totoplanSave;
    if (h && h.play === 'played') return { at: 'played' };
    // The window speaks of the latest request: after a later one its words are not about the open question.
    return h && h.play === 'unknown' ? { at: 'unknown', text: h.latest === 'unknown' ? errorWindowText() : '' } : null;
  }
  // Ready for the next play: an earlier answer is forgotten.
  function listenForPlay() {
    hookAnswers();
    if (window.__totoplanSave) window.__totoplanSave.play = null;
  }

  // The same object the page's own play() builds. Returns why it does not fit the coupon, or null.
  function couponMismatch(st, c) {
    if (st.selections.length !== c.block_count || !sameNumber(Number(st.couponAmountTotal), c.price_try)) return 'price_mismatch';
    if (Number(st.multiplier) !== 1) return 'price_mismatch';
    if (typeof c.program_no !== 'number') return 'program_unknown';
    return Number(st.drawid) === c.program_no ? null : 'program_mismatch';
  }
  function isSaveData(st) {
    return !!st && typeof st === 'object' && Array.isArray(st.selections) && 'drawid' in st && 'couponAmountTotal' in st && 'multiplier' in st;
  }
  function isBlockData(p) { return !!p && typeof p.columnAmount === 'number' && !!p.columnSelections; }

  // Both enter the preview or return the reason why not. Every name is checked before anything is touched.
  function previewPhone(c) {
    var w = document.querySelector('.superTototMobileWrap'), m = w && w.__vue__, v = m && m.$parent;
    if (!v || typeof m.$emit !== 'function' || typeof v.updateCouponData !== 'function' || !isSaveData(v.STCoupon) ||
        !Array.isArray(v.couponColomns) || !v.playingCoupons || typeof v.preview !== 'boolean' || v.drawId === undefined) {
      return 'page_changed_layout';
    }
    v.updateCouponData();
    var blocks = v.couponColomns.map(function (col) { return v.playingCoupons[col]; });
    if (!blocks.length || !blocks.every(isBlockData)) return 'page_changed_layout';
    v.STCoupon.selections = blocks.filter(function (p) { return p.columnAmount > 0; });
    v.STCoupon.drawid = v.drawId;
    var bad = couponMismatch(v.STCoupon, c);
    if (bad) return bad;
    m.$emit('updatePreview', true);
    return null;
  }

  function desktopComponent() {
    var el = document.getElementById('sporToto'), queue = el && el.__vue__ ? [el.__vue__] : [];
    for (var i = 0; i < queue.length && i < 50; i++) {
      var v = queue[i];
      if (v.playingCouponA && typeof v.calcCouponAmount === 'function') return v;
      queue = queue.concat(v.$children || []);
    }
    return null;
  }
  function previewDesktop(c) {
    var v = desktopComponent();
    var store = v && v.$store && v.$store.state && v.$store.state.modules && v.$store.state.modules.sportoto;
    if (!store || store.drawid === undefined || !isSaveData(v.STCoupon) || typeof v.preview !== 'boolean') return 'page_changed_layout';
    v.calcCouponAmount();
    var blocks = COLUMN_NAMES.map(function (n) { return v['playingCoupon' + n]; });
    if (!blocks.every(isBlockData)) return 'page_changed_layout';
    v.STCoupon.selections = blocks.filter(function (p) { return p.columnAmount > 0; });
    v.STCoupon.drawid = store.drawid;
    var bad = couponMismatch(v.STCoupon, c);
    if (bad) return bad;
    v.preview = true;
    return null;
  }

  // Closes our save dialog and leaves the preview, without saving. Resolves true when the form is back.
  function leaveSave(run) {
    var closed = Promise.resolve(true);
    if (saveDialog()) {
      var close = successText() ? dialogButton(['Bültene Geri Dön', 'KAPAT']) : dialogButton(['Vazgeç']);
      if (!close || !run.tap(close)) return Promise.resolve(false);
      closed = run.wait(function () { return !saveDialog(); }, 3000);
    }
    return closed.then(function (ok) {
      if (!ok) return false;
      return sleep(150).then(function () {
        // The back control exists only in the preview ("Bültene Geri Dön" has already left it).
        var back = inPreview() ? document.querySelector('.superTototMobileWrap.preview .headers .goBackST, #sporToto .comeBackPreview') : null;
        if (back && !run.tap(back)) return false;
        return run.wait(function () { return !saveDialog() && !inPreview() && probe().ok; }, 5000).then(function (v) { return !!v; });
      });
    });
  }

  var AUTOSAVE = {
    login: loginState,
    view: viewState,
    checked: checkedSigns,
    outcome: playShown,
    answered: playAnswered,
    listen: listenForPlay,

    // Opens the dealer's own login dialog (the header button is hidden on the phone page, a click still works).
    openLogin: function (run) {
      if (loginState() === 'in') return { ok: true };
      var b = document.querySelector('.user .loginBtn.login');
      if (!b) return { ok: false, reason: 'page_changed_layout' };
      return run.tap(b) ? { ok: true } : { ok: false, reason: run.refusal() };
    },

    prepare: function (run, c) {
      function fail(step, reason, message) {
        var o = { ok: false, step: step, reason: run.cancelled ? 'user_stop' : reason };
        if (message) o.message = message;
        return o;
      }
      if (loginState() === 'out') return fail('open', 'logged_out');
      // A window of the dealer in the way: the app lets the user close it, then tries again.
      if (viewState() === 'dialog') return fail('open', 'dialog');
      if (viewState() !== 'form') return fail('open', 'form_not_found');
      hookAnswers();
      var reason = isDesktop() ? previewDesktop(c) : previewPhone(c);
      if (reason) return fail('open', reason);
      var tries = 0;
      // The dialog is loaded on demand: the first click can be lost.
      function openDialog() {
        if (!saveDialog()) {
          var disk = diskButton();
          if (!disk) return Promise.resolve(fail('open', 'save_not_found'));
          if (!run.tap(disk)) return Promise.resolve(fail('open', run.refusal()));
        }
        tries++;
        return run.wait(function () {
          if (couponNameInput()) return { at: 'name' };
          if (successText()) return { at: 'stale' };
          if (loginDialog() || loginState() === 'out') return { at: 'logout' };
          var e = errorPopup();
          return e ? { at: 'error', text: popupText(e) } : null;
        }, 3000).then(function (seen) {
          if (!seen) return !run.cancelled && tries < 4 ? openDialog() : fail('open', 'timeout');
          if (seen.at === 'logout') return fail('open', 'logged_out');
          if (seen.at === 'error') return fail('open', 'dealer_message', seen.text);
          if (seen.at === 'stale') return fail('open', 'unexpected_page');
          return typeName();
        });
      }
      function typeName() {
        var inp = couponNameInput();
        if (inp.maxLength > 0 && c.name.length > inp.maxLength) return fail('name', 'name_too_long');
        setInputValue(inp, c.name);
        // The label turns active once the page's own model holds a name.
        return sleep(150).then(function () {
          return run.wait(function () {
            var now = couponNameInput(), label = now && now.parentElement.querySelector('label');
            return now && now.value === c.name && (!label || label.classList.contains('active'));
          }, 3000);
        }).then(function (ok) { return ok ? { ok: true, step: 'name' } : fail('name', 'name_failed'); });
      }
      return run.wait(diskButton, 5000).then(function (disk) {
        if (!disk) return fail('open', inPreview() ? 'save_not_found' : 'page_changed_layout');
        return openDialog();
      });
    },

    confirm: function (run, c) {
      function fail(reason, certain, message) {
        var o = { ok: false, step: 'confirm', reason: run.cancelled ? 'user_stop' : reason, certain: certain };
        if (message) o.message = message;
        return o;
      }
      var inp = couponNameInput();
      if (!inp || inp.value !== c.name) return fail('name_failed', true);
      if (loginState() === 'out') return fail('logged_out', true);
      if (successText()) return fail('unexpected_page', true);
      var buttons = all('#SporTototSave .btnWrap button').filter(function (b) { return txt(b) === 'Kaydet' && !b.disabled; });
      if (buttons.length !== 1) return fail('save_not_found', true);
      hookAnswers();
      if (window.__totoplanSave) window.__totoplanSave.last = null;
      if (errorPopup()) return fail('dealer_message', true, popupText(errorPopup()));
      if (!run.tap(buttons[0])) return fail(run.refusal(), true);
      run.pressed = true;
      var sign = null, signAt = 0;
      return run.wait(function () {
        var outcome = saveOutcome();
        if (outcome) return outcome;
        var now = troubleSign();
        if (now && !sign) signAt = Date.now();
        if (now && (!sign || now.reason === 'logged_out')) sign = now;
        return sign && Date.now() - signAt >= SIGN_WAIT_MS ? { at: 'sign' } : null;
      }, 30000).then(function (seen) {
        if (seen && seen.at === 'saved') return { ok: true, step: 'confirm', certain: true };
        if (seen && seen.at === 'network') return fail('network', false, seen.text);
        if (seen && seen.at === 'refused') return fail('dealer_message', true, seen.text);
        // No answer to the save: the coupon may or may not be saved.
        return sign ? fail(sign.reason, false, sign.text) : fail('timeout', false);
      });
    },

    next: function (run) {
      // When only the server's answer told of the success, give the dialog a moment to show it.
      var shown = saveDialog() ? run.wait(successText, 2000) : Promise.resolve(null);
      return shown.then(function () { return leaveSave(run); }).then(function (ok) {
        return ok ? { ok: true, reload: false } : { ok: false, reload: false, reason: run.cancelled ? 'user_stop' : 'reset_failed' };
      });
    },

    abort: function (run) {
      // A preview entered just before may not be drawn yet.
      return sleep(150).then(function () {
        if (!saveDialog() && !inPreview()) return true;
        return leaveSave(run);
      }).then(function () { return { ok: true }; });
    },

    parts: function () {
      var w = document.querySelector('.superTototMobileWrap');
      var buttons = '.superTototMobileWrap .actionsFooter > *, #sporToto .STBtnWrap button';
      return {
        has: {
          nuxt: !!window.$nuxt,
          axios: !!(window.$nuxt && window.$nuxt.$axios && window.$nuxt.$axios.interceptors),
          phone: !!w,
          phoneVue: !!(w && w.__vue__),
          desktop: !!document.getElementById('sporToto'),
          desktopVue: !!desktopComponent(),
          form: probe().ok,
          preview: inPreview(),
          disk: !!diskButton(),
          saveDialog: !!saveDialog(),
          userBlock: !!document.querySelector('.user')
        },
        buttons: buttonNames(buttons),
        dialogs: all('.v--modal-overlay').filter(visible).map(txt)
      };
    }
  };
