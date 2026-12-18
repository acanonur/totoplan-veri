  // ---- iddaa.com ----
  // Desktop template: checkboxes column{block1..4}-{match1..15}-{1|0|2} with label[for]. label.click() registers.
  // Phone template: tab buttons "A Kolonu".."D Kolonu" (one block at a time) and buttons[aria-pressed] with the signs 1, 0, 2.
  // Both are handled. The draw is '0'. Sign index 0='1', 1='0', 2='2'.
  var BLOCKS = 4;
  var CODES = ['1', '0', '2'];
  var progCache = null;

  function chk(b, m, s) { return document.getElementById('column' + (b + 1) + '-' + m + '-' + CODES[s]); }
  function chkLabel(b, m, s) { return document.querySelector('label[for="column' + (b + 1) + '-' + m + '-' + CODES[s] + '"]'); }

  function isDesktop() { return !!document.getElementById('column1-1-1'); }

  // Phone template helpers.
  function tabBtns() { return all('nav button').filter(function (e) { return /^[A-D] Kolonu$/.test(txt(e)); }); }
  function signBtns() {
    return all('button[aria-pressed]').filter(function (e) {
      var sp = e.querySelectorAll('span');
      return sp.length >= 2 && /^[102]$/.test(txt(sp[0])) && /^%/.test(txt(sp[1]));
    });
  }
  function activeTab() {
    var u = document.querySelector('nav span[aria-hidden="true"]');
    var m = u && /translateX\((-?\d+(?:\.\d+)?)%\)/.exec(u.getAttribute('style') || '');
    return m ? Math.round(parseFloat(m[1]) / 100) : -1;
  }

  function summaryValue(labels) {
    var spans = all('span');
    for (var i = 0; i < spans.length; i++) {
      if (labels.indexOf(txt(spans[i])) >= 0) {
        var n = spans[i].nextElementSibling;
        if (n) return parseTl(txt(n));
      }
    }
    return null;
  }

  function probe() {
    if (isDesktop()) {
      var blocks = 0;
      for (var b = 0; b < 6; b++) {
        var n = 0;
        for (var m = 1; m <= ROWS; m++) for (var s = 0; s < 3; s++) if (chk(b, m, s) && chkLabel(b, m, s)) n++;
        if (n === 0) continue;
        if (n !== ROWS * 3) return { ok: false, reason: 'layout_mismatch', rows: n / 3, blocks: blocks };
        blocks++;
      }
      if (blocks !== BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: blocks };
    } else {
      var t = tabBtns(), sb = signBtns();
      if (t.length === 0 && sb.length === 0) return { ok: false, reason: 'form_not_found', rows: 0, blocks: 0 };
      if (t.length !== BLOCKS || sb.length !== ROWS * 3) return { ok: false, reason: 'layout_mismatch', rows: sb.length / 3, blocks: t.length };
      for (var i = 0; i < sb.length; i++) {
        if (txt(sb[i].querySelector('span')) !== CODES[i % 3]) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: t.length };
      }
    }
    if (summaryValue(['Kupon Tutarı', 'Kupon Bedeli']) == null || summaryValue(['Kolon Adedi']) == null) return { ok: false, reason: 'price_not_found', rows: ROWS, blocks: BLOCKS };
    return { ok: true, rows: ROWS, blocks: BLOCKS };
  }

  function programNo() {
    if (progCache != null) return Promise.resolve(progCache);
    return getJson('https://sportotov2.iddaa.com/SporToto', 4000).then(function (j) {
      var n = j && j.data && j.data.gameCycleNo;
      progCache = n ? Number(n) : null;
      return progCache;
    });
  }

  function multiplier() {
    var sel = document.getElementById('sporToto-multiplier-select');
    if (sel) {
      if (sel.value === '1') return Promise.resolve(true);
      setSelectValue(sel, 1);
      return sleep(200).then(function () { return sel.value === '1'; });
    }
    var inpEl = document.getElementById('sporToto-multiplier');
    if (inpEl) {
      if (inpEl.value === '1') return Promise.resolve(true);
      setInputValue(inpEl, 1);
      return sleep(200).then(function () { return inpEl.value === '1'; });
    }
    return Promise.resolve(null);
  }

  // Sets the visible block (desktop: block b; phone: the active tab) to masks (null = empty). Returns true when the page matches.
  function applyDesktop(b, masks) {
    for (var m = 1; m <= ROWS; m++) {
      var want = masks ? signsOf(masks[m - 1]) : [];
      for (var s = 0; s < 3; s++) {
        var e = chk(b, m, s), l = chkLabel(b, m, s);
        if (!e || !l) return false;
        if (e.checked !== (want.indexOf(s) >= 0)) l.click();
      }
    }
    return true;
  }
  function matchesDesktop(b, masks) {
    for (var m = 1; m <= ROWS; m++) {
      var want = masks ? signsOf(masks[m - 1]) : [];
      for (var s = 0; s < 3; s++) if (chk(b, m, s).checked !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }
  function applyPhone(masks) {
    var sb = signBtns();
    if (sb.length !== ROWS * 3) return false;
    for (var i = 0; i < sb.length; i++) {
      var want = masks ? signsOf(masks[Math.floor(i / 3)]) : [];
      if ((sb[i].getAttribute('aria-pressed') === 'true') !== (want.indexOf(i % 3) >= 0)) sb[i].click();
    }
    return true;
  }
  function matchesPhone(masks) {
    var sb = signBtns();
    if (sb.length !== ROWS * 3) return false;
    for (var i = 0; i < sb.length; i++) {
      var want = masks ? signsOf(masks[Math.floor(i / 3)]) : [];
      if ((sb[i].getAttribute('aria-pressed') === 'true') !== (want.indexOf(i % 3) >= 0)) return false;
    }
    return true;
  }
  function gotoPhoneTab(b) {
    var t = tabBtns()[b];
    if (!t) return Promise.resolve(false);
    if (activeTab() !== b) t.click();
    return waitFor(function () { return activeTab() === b && signBtns().length === ROWS * 3; }, 3000, 50)
      .then(function (ok) { return ok ? sleep(150).then(function () { return true; }) : false; });
  }

  function setBlock(b, masks) {
    if (isDesktop()) {
      if (!applyDesktop(b, masks)) return Promise.resolve(false);
      return waitFor(function () { return matchesDesktop(b, masks); }, 1500, 60).then(function (v) { return !!v; });
    }
    return gotoPhoneTab(b).then(function (ok) {
      if (!ok || !applyPhone(masks)) return false;
      return waitFor(function () { return matchesPhone(masks); }, 1500, 60).then(function (v) { return !!v; });
    });
  }

  function clearAll() {
    if (isDesktop()) {
      for (var b = 0; b < BLOCKS; b++) if (!applyDesktop(b, null)) return Promise.resolve(false);
      return waitFor(function () { for (var k = 0; k < BLOCKS; k++) if (!matchesDesktop(k, null)) return false; return true; }, 1500, 60).then(function (v) { return !!v; });
    }
    var k = 0;
    function next() {
      if (k >= BLOCKS) return gotoPhoneTab(0).then(function () { return true; });
      var cur = k++;
      return gotoPhoneTab(cur).then(function (ok) {
        if (!ok || !applyPhone(null)) return false;
        return waitFor(function () { return matchesPhone(null); }, 1500, 60).then(function (v) { return v ? next() : false; });
      });
    }
    return next();
  }

  function readBack() { return { columns: summaryValue(['Kolon Adedi']), price: summaryValue(['Kupon Tutarı', 'Kupon Bedeli']) }; }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };
