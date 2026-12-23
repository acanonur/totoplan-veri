  // ---- Nesine ----
  // Inputs have ids m-c-{row0}-{block0}-{sign0}, sign 0='1', 1='X', 2='2'. The CSS classes are hashed, so only ids are used.
  var BLOCKS = 4;
  var progCache = null;

  function inp(r, b, s) { return document.getElementById('m-c-' + r + '-' + b + '-' + s); }

  function probe() {
    var all3 = all('input[id^="m-c-"]');
    var blocks = 0;
    for (var b = 0; b < 8; b++) {
      var n = 0;
      for (var r = 0; r < ROWS; r++) for (var s = 0; s < 3; s++) if (inp(r, b, s)) n++;
      if (n === 0) continue;
      if (n !== ROWS * 3) return { ok: false, reason: 'layout_mismatch', rows: n / 3, blocks: blocks };
      blocks++;
    }
    if (all3.length === 0) return { ok: false, reason: 'form_not_found', rows: 0, blocks: 0 };
    if (blocks !== BLOCKS || all3.length !== ROWS * 3 * BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: blocks };
    if (!priceEl()) return { ok: false, reason: 'price_not_found', rows: ROWS, blocks: blocks };
    return { ok: true, rows: ROWS, blocks: blocks };
  }

  function priceEl() {
    var spans = all('span');
    for (var i = 0; i < spans.length; i++) {
      if (txt(spans[i]) === 'Kupon Tutarı' && spans[i].parentElement) {
        var s = spans[i].parentElement.querySelector('strong');
        if (s) return s;
      }
    }
    return null;
  }

  function programNo() {
    if (progCache != null) return Promise.resolve(progCache);
    // The dealer's own coupon draft, if it carries a programme number.
    try {
      var d = JSON.parse(sessionStorage.getItem('SportotoCouponDraft') || 'null');
      var n = d && (d.ProgramNo || d.pNo || d.ProgramId);
      if (n) { progCache = Number(n); return Promise.resolve(progCache); }
    } catch (e) { /* ignore */ }
    // The same public JSON the page itself loads for the programme.
    return getJson('https://st.nesine.com/v2/Program', 4000).then(function (j) {
      var n = j && j.d && j.d.pNo;
      progCache = n ? Number(n) : null;
      return progCache;
    });
  }

  function multiplier() {
    var sel = document.getElementById('multiply-select');
    if (!sel) return Promise.resolve(null);
    if (sel.value === '1') return Promise.resolve(true);
    setSelectValue(sel, 1);
    return sleep(150).then(function () { return sel.value === '1'; });
  }

  function clearAll() {
    all('input[id^="m-c-"]:checked').forEach(function (e) { e.click(); });
    return sleep(80).then(function () { return all('input[id^="m-c-"]:checked').length === 0; });
  }

  function setBlock(b, masks) {
    for (var r = 0; r < ROWS; r++) {
      var want = signsOf(masks[r]);
      for (var s = 0; s < 3; s++) {
        var e = inp(r, b, s);
        if (!e) return Promise.resolve(false);
        if (e.checked !== (want.indexOf(s) >= 0)) e.click();
      }
    }
    return sleep(80).then(function () {
      for (var r2 = 0; r2 < ROWS; r2++) {
        var w2 = signsOf(masks[r2]);
        for (var s2 = 0; s2 < 3; s2++) if (inp(r2, b, s2).checked !== (w2.indexOf(s2) >= 0)) return false;
      }
      return true;
    });
  }

  function readBack() {
    var el = priceEl();
    // The page shows only the price. With the multiplier at 1 the column count is price / 10.
    return { columns: null, price: el ? parseTl(txt(el)) : null };
  }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };

  // ---- Nesine: automatic saving ----
  // The page keeps one URL: the form (action bar "Kaydet" with an icon), then a preview with #couponName, "Geri" and a
  // second "Kaydet", then a success view. In play mode "Onayla" stands where the second "Kaydet" is.
  // Also what the page says when a request failed: these do not tell that nothing was saved.
  var GENERIC_FAILURE = /işleminiz gerçekleştirilemedi|hata oluştu|bir hata/;
  var PLAYED = /kuponunuz oynanmıştır/;
  // Words of a saved coupon (not "kaydedilemedi" or "kaydedilmedi").
  var SAVED = /kaydedil(di|miş)/;
  // What the page says when it cannot tell whether a coupon was played: in the result view, or in a dialog.
  var NO_ANSWER_YET = /henüz cevap alınamamıştır/;
  var CHECK_IF_PLAYED = /oynanıp oynanmadığını/;
  var ACTIONS = '#sportoto-snapshot [data-test-id="actions"] button';

  function actionButtons(title) {
    return all(ACTIONS).filter(function (b) { return String(b.getAttribute('title') || '').trim() === title; });
  }
  function oneButton(title) {
    var list = actionButtons(title).filter(function (b) { return !b.disabled; });
    return list.length === 1 ? list[0] : null;
  }
  function nameInput() { return document.getElementById('couponName'); }
  // The action bar's save button, of the form or of the preview, also while it is disabled.
  function saveButton() { return actionButtons('Kaydet')[0] || null; }
  function previewHas(name) { return !!nameInput() && nameInput().value === name; }

  function isGeneric(d) { return GENERIC_FAILURE.test(lowerTr(txt(d.el))); }
  function saysPlayed(d) { return PLAYED.test(lowerTr(txt(d.el))); }
  function saysSaved(d) { return SAVED.test(lowerTr(txt(d.el))); }
  function playedView() {
    var s = document.getElementById('sportoto-snapshot');
    return !!s && PLAYED.test(lowerTr(s.textContent));
  }
  // The text to quote: of the error dialog if there is one, else of the latest.
  function quoted(shown) {
    var errors = shown.filter(isGeneric);
    var d = (errors.length ? errors : shown).slice(-1)[0];
    return d ? dialogText(d.el) : '';
  }
  // Proof that the dealer refused this very save: the page's request is over, a dialog came with that moment, the preview
  // with this name is still there and no dialog since the press only speaks of an error or tells of a saved coupon.
  function isRefusal(own, doubt, name) { return own.length > 0 && !doubt && previewHas(name); }

  // Only IsLogin() is called, the page's own gate before saving.
  function loginState() {
    var m = window.Nesine && window.Nesine.Instances && window.Nesine.Instances.Membership;
    if (m && typeof m.IsLogin === 'function') return m.IsLogin() ? 'in' : 'out';
    return document.querySelector('[data-test-id="header-register-btn"], [data-test-id="mobile-header-login-btn"]') ? 'out' : 'unknown';
  }

  function savedView() {
    var s = document.getElementById('sportoto-snapshot');
    if (!s || nameInput()) return false;
    if (s.querySelector('a[href="/kuponlarim/sportoto-kayitli"]')) return true;
    return all('h1, h2, h3, h4, h5', s).some(function (h) { return /başarıyla kaydedil/.test(lowerTr(h.textContent)); });
  }

  // The page's own words about a play: its result view takes the place of the form, an open question comes there or in a
  // dialog. A result elsewhere is not ours: the basket of the dealer's other game stands on the same page and uses the
  // same words.
  function playOutcome() {
    var s = document.getElementById('sportoto-snapshot');
    if (s && saying(all('h1, h2, h3, h4, h5', s), PLAYED)) return { at: 'played' };
    var said = s && saying([s], NO_ANSWER_YET);
    if (said) return { at: 'unknown', text: txt(said) };
    if (!CHECK_IF_PLAYED.test(lowerTr(document.body.textContent))) return null;
    var dialog = dialogEls().filter(function (e) { return saying([e], CHECK_IF_PLAYED); })[0];
    if (dialog) return { at: 'unknown', text: dialogText(dialog) };
    said = s && saying([s], CHECK_IF_PLAYED);
    return said ? { at: 'unknown', text: txt(said) } : null;
  }

  function viewState() {
    if (nameInput() || actionButtons('Onayla').length) return 'preview';
    if (savedView()) return 'saved';
    return probe().ok && document.getElementById('multiply-select') ? 'form' : 'other';
  }

  var AUTOSAVE = {
    login: loginState,
    view: viewState,
    outcome: playOutcome,
    checked: function () {
      var inputs = all('input[id^="m-c-"]');
      return inputs.length ? inputs.filter(function (e) { return e.checked; }).length : null;
    },

    openLogin: function () {
      // The address the page's own code uses. Nothing is filled or submitted there.
      location.assign('/uyelik/giris?RedirectUrl=' + encodeURIComponent(location.origin + '/sportoto'));
      return { ok: true };
    },

    prepare: function (run, c) {
      function fail(step, reason, message) {
        var o = { ok: false, step: step, reason: run.cancelled ? 'user_stop' : reason };
        if (message) o.message = message;
        return o;
      }
      if (loginState() === 'out') return fail('open', 'logged_out');
      if (viewState() !== 'form') return fail('open', 'form_not_found');
      return run.wait(function () { return oneButton('Kaydet'); }, 3000).then(function (save) {
        if (!save) return fail('open', 'save_not_found');
        var dialogs = watchDialogs(), request = watchRequest(saveButton);
        if (!run.tap(save)) {
          request.stop();
          return fail('open', run.refusal());
        }
        return run.wait(function () {
          var shown = dialogs.look();
          if (nameInput()) return { at: 'name' };
          if (loginState() === 'out') return { at: 'logout' };
          var own = dialogsOfRequest(shown, request.over());
          return own.length ? { at: 'dialog', text: quoted(own) } : null;
        }, 25000).then(function (seen) {
          request.stop();
          if (!seen) {
            var shown = dialogs.look();
            return shown.length ? fail('open', 'dealer_message', quoted(shown)) : fail('open', 'timeout');
          }
          if (seen.at === 'logout') return fail('open', 'logged_out');
          if (seen.at === 'dialog') return fail('open', 'dealer_message', seen.text);
          if (actionButtons('Onayla').length) return fail('open', 'unsafe_page');
          return run.wait(function () { var p = priceEl(); return p && sameNumber(parseTl(txt(p)), c.price_try); }, 3000).then(function (priceOk) {
            var inp = nameInput();
            if (!priceOk) return fail('open', 'price_mismatch');
            if (!inp) return fail('name', 'name_failed');
            if (c.name.length > (inp.maxLength > 0 ? inp.maxLength : 20)) return fail('name', 'name_too_long');
            setInputValue(inp, c.name);
            return sleep(150).then(function () {
              var now = nameInput();
              return !run.cancelled && now && now.value === c.name ? { ok: true, step: 'name' } : fail('name', 'name_failed');
            });
          });
        });
      });
    },

    confirm: function (run, c) {
      function fail(reason, certain, message) {
        var o = { ok: false, step: 'confirm', reason: run.cancelled ? 'user_stop' : reason, certain: certain };
        if (message) o.message = message;
        return o;
      }
      var inp = nameInput();
      if (!inp || inp.value !== c.name) return fail('name_failed', true);
      if (loginState() === 'out') return fail('logged_out', true);
      if (actionButtons('Onayla').length) return fail('unsafe_page', true);
      return run.wait(function () { return oneButton('Kaydet'); }, 3000).then(function (save) {
        if (!save) return fail('save_not_found', true);
        // The name must still be there at the moment of the click.
        if (!nameInput() || nameInput().value !== c.name) return fail('name_failed', true);
        var dialogs = watchDialogs(), request = watchRequest(saveButton), doubt = false;
        if (!run.tap(save)) {
          request.stop();
          return fail(run.refusal(), true);
        }
        run.pressed = true;
        return run.wait(function () {
          var shown = dialogs.look();
          doubt = doubt || shown.some(function (d) { return isGeneric(d) || saysSaved(d); });
          if (playedView()) return { at: 'played' };
          if (savedView()) return { at: 'saved' };
          if (shown.some(saysPlayed)) return { at: 'played' };
          var endedAt = request.over();
          if (!endedAt) return null;
          var own = dialogsOfRequest(shown, endedAt);
          return { at: 'over', shown: own, refused: isRefusal(own, doubt, c.name) };
        }, 30000).then(function (seen) {
          request.stop();
          if (seen && seen.at === 'saved') return { ok: true, step: 'confirm', certain: true };
          if (seen && seen.at === 'played') return fail('unexpected_page', false);
          // Over without proof of a refusal, or the limit: the coupon may or may not be saved.
          var shown = seen ? seen.shown : dialogs.look();
          if (!shown.length) return fail('timeout', false);
          return fail('dealer_message', !!seen && seen.refused, quoted(shown));
        });
      });
    },

    // The form does not come back after a save: the app loads the start page again.
    next: function () { return { ok: true, reload: true }; },

    abort: function (run) {
      var back = nameInput() ? oneButton('Geri') : null, form = nameInput() ? null : saveButton();
      if (back) run.tap(back);
      // The price request still runs: its answer will open the preview, whatever happens here.
      return { ok: true, reload: !!form && form.disabled };
    },

    parts: function () {
      var m = window.Nesine && window.Nesine.Instances && window.Nesine.Instances.Membership;
      return {
        has: {
          snapshot: !!document.getElementById('sportoto-snapshot'),
          form: probe().ok,
          multiply: !!document.getElementById('multiply-select'),
          actions: all(ACTIONS).length > 0,
          couponName: !!nameInput(),
          success: savedView(),
          isLogin: !!(m && typeof m.IsLogin === 'function'),
          headerLogin: !!document.querySelector('[data-test-id="header-register-btn"], [data-test-id="mobile-header-login-btn"]')
        },
        buttons: buttonNames(ACTIONS),
        dialogs: dialogEls().map(txt)
      };
    }
  };
