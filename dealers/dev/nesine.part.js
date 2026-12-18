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
