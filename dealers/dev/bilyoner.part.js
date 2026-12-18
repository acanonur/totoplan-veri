  // ---- Bilyoner ----
  // One block is shown at a time. Tabs are radio inputs #spor-toto-play-tab_0.._3. The pills are re-rendered after a tab switch,
  // so after every tab click we wait and query the pills again. Pills have no ids; position gives the sign (1, X, 2).
  var BLOCKS = 4;
  var progCache = null;

  function tabs() { return all('input[id^="spor-toto-play-tab_"]'); }
  function items() { return all('.spor-toto-item'); }
  function pillsOf(item) { return all('.spor-toto-pill', item); }
  function isActive(p) { return p.classList.contains('spor-toto-pill--active'); }
  function infoValue(kind) { return document.querySelector('.info.' + kind + ' .value'); }

  function probe() {
    var t = tabs();
    if (t.length === 0) return { ok: false, reason: 'form_not_found', rows: 0, blocks: 0 };
    var it = items();
    if (it.length !== ROWS) return { ok: false, reason: 'layout_mismatch', rows: it.length, blocks: t.length };
    var want = ['1', 'X', '2'];
    for (var r = 0; r < it.length; r++) {
      var ps = pillsOf(it[r]);
      if (ps.length !== 3) return { ok: false, reason: 'layout_mismatch', rows: it.length, blocks: t.length };
      for (var s = 0; s < 3; s++) {
        var lab = txt(ps[s].querySelector('.spor-toto-pill__label'));
        if (lab !== want[s]) return { ok: false, reason: 'layout_mismatch', rows: it.length, blocks: t.length };
      }
    }
    if (t.length !== BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: it.length, blocks: t.length };
    if (!infoValue('tutar') || !infoValue('kolon')) return { ok: false, reason: 'price_not_found', rows: it.length, blocks: t.length };
    return { ok: true, rows: ROWS, blocks: t.length };
  }

  function programNo() {
    if (progCache != null) return Promise.resolve(progCache);
    return getJson('https://apingw.bilyoner.com/sto/programs/active', 4000).then(function (j) {
      var n = j && j.gameCycleEntityModel && j.gameCycleEntityModel.gcNo;
      progCache = n ? Number(n) : null;
      return progCache;
    });
  }

  function multiplier() {
    var m = document.getElementById('multiplier');
    if (!m) return Promise.resolve(null);
    if (m.value === '1') return Promise.resolve(true);
    setInputValue(m, 1);
    return sleep(200).then(function () { return m.value === '1'; });
  }

  function gotoTab(b) {
    var t = tabs()[b];
    if (!t) return Promise.resolve(false);
    if (!t.checked) t.click();
    // Wait for the tab to be active and the pills to be drawn again.
    return waitFor(function () { var x = tabs()[b]; return x && x.checked && items().length === ROWS && pillsOf(items()[0]).length === 3; }, 3000, 50)
      .then(function (ok) { return ok ? sleep(150).then(function () { return true; }) : false; });
  }

  function applyBlock(masks, clearOnly) {
    var it = items();
    if (it.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = clearOnly ? [] : signsOf(masks[r]);
      var ps = pillsOf(it[r]);
      for (var s = 0; s < 3; s++) if (isActive(ps[s]) !== (want.indexOf(s) >= 0)) ps[s].click();
    }
    return true;
  }

  function matches(masks) {
    var it = items();
    if (it.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = masks ? signsOf(masks[r]) : [];
      var ps = pillsOf(it[r]);
      for (var s = 0; s < 3; s++) if (isActive(ps[s]) !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }

  function setBlock(b, masks) {
    return gotoTab(b).then(function (ok) {
      if (!ok) return false;
      applyBlock(masks, false);
      return waitFor(function () { return matches(masks); }, 1500, 60).then(function (v) { return !!v; });
    });
  }

  function clearAll() {
    var b = 0;
    function next() {
      if (b >= BLOCKS) return gotoTab(0).then(function () { return true; });
      var cur = b++;
      return gotoTab(cur).then(function (ok) {
        if (!ok) return false;
        applyBlock(null, true);
        return waitFor(function () { return matches(null); }, 1500, 60).then(function (v) { return v ? next() : false; });
      });
    }
    return next();
  }

  function readBack() {
    var p = infoValue('tutar'), k = infoValue('kolon');
    return { columns: k ? parseTl(txt(k)) : null, price: p ? parseTl(txt(p)) : null };
  }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };
