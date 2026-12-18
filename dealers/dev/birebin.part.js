  // ---- Birebin ----
  // Rows are div.st-row[data-match=1..15]. Each block cell is div.st-pick.col-{a..e} with checkbox ids ch-{match}-{a..e}-{1|x|2}.
  // Only label.click() reaches the page's own state. input.click() and setting checked do not.
  var BLOCKS = 5;
  var LETTERS = ['a', 'b', 'c', 'd', 'e'];
  var SIGNS = ['1', 'x', '2'];

  function box(m, b, s) { return document.getElementById('ch-' + m + '-' + LETTERS[b] + '-' + SIGNS[s]); }
  function lab(m, b, s) { return document.querySelector('label[for="ch-' + m + '-' + LETTERS[b] + '-' + SIGNS[s] + '"]'); }

  function probe() {
    var rows = all('div.st-row[data-match]');
    if (rows.length === 0) return { ok: false, reason: 'form_not_found', rows: 0, blocks: 0 };
    if (rows.length !== ROWS) return { ok: false, reason: 'layout_mismatch', rows: rows.length, blocks: 0 };
    var blocks = 0;
    for (var b = 0; b < LETTERS.length; b++) {
      var n = 0;
      for (var m = 1; m <= ROWS; m++) for (var s = 0; s < 3; s++) if (box(m, b, s) && lab(m, b, s)) n++;
      if (n === 0) continue;
      if (n !== ROWS * 3) return { ok: false, reason: 'layout_mismatch', rows: n / 3, blocks: blocks };
      blocks++;
    }
    if (blocks !== BLOCKS) return { ok: false, reason: 'layout_mismatch', rows: ROWS, blocks: blocks };
    if (!document.getElementById('gamecols') || !document.getElementById('total')) return { ok: false, reason: 'price_not_found', rows: ROWS, blocks: blocks };
    return { ok: true, rows: ROWS, blocks: blocks };
  }

  // Birebin shows no programme number before the first sign is clicked. Its own draft (localStorage 'stoto-oyna-taslak')
  // survives between weeks and cannot tell us which session wrote it, so it is NOT used. The script reports null, and the
  // app must treat the programme as unchecked (program_checked false) for this dealer.
  function programNo() { return Promise.resolve(null); }

  function multiplier() {
    var sel = document.getElementById('Misli');
    if (!sel) return Promise.resolve(null);
    if (sel.value === '1') return Promise.resolve(true);
    setSelectValue(sel, 1);
    return sleep(200).then(function () { return sel.value === '1'; });
  }

  function clearAll() {
    all('input[id^="ch-"]:checked').forEach(function (e) {
      var l = document.querySelector('label[for="' + e.id + '"]');
      if (l) l.click();
    });
    return sleep(100).then(function () { return all('input[id^="ch-"]:checked').length === 0; });
  }

  function state(b, masks) {
    for (var m = 1; m <= ROWS; m++) {
      var want = signsOf(masks[m - 1]);
      for (var s = 0; s < 3; s++) if (box(m, b, s).checked !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }

  function setBlock(b, masks) {
    for (var m = 1; m <= ROWS; m++) {
      var want = signsOf(masks[m - 1]);
      for (var s = 0; s < 3; s++) {
        var e = box(m, b, s), l = lab(m, b, s);
        if (!e || !l) return Promise.resolve(false);
        if (e.checked !== (want.indexOf(s) >= 0)) l.click();
      }
    }
    return waitFor(function () { return state(b, masks); }, 1500, 60).then(function (v) { return !!v; });
  }

  function readBack() {
    var c = document.getElementById('gamecols'), t = document.getElementById('total');
    return { columns: c ? parseTl(txt(c)) : null, price: t ? parseTl(txt(t)) : null };
  }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };
