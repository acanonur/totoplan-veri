  // ---- Misli (desktop template only) ----
  // Cells are #sporToto tbody.couponWrapper tr.couponItem > td[data-column=9..23] input[type=checkbox]; block A = 9-11, B = 12-14, ... E = 21-23.
  // The inputs have no ids. input.click() registers. The phone template (tabs, no table) is refused with reason mobile_template:
  // the manifest asks for a desktop user agent for this dealer.
  var BLOCKS = 5;
  var progCache = null;

  function rowsEl() { return all('#sporToto tbody.couponWrapper tr.couponItem'); }
  function cell(row, b, s) { return row.querySelector('td[data-column="' + (9 + b * 3 + s) + '"] input[type="checkbox"]'); }

  function probe() {
    var rows = rowsEl();
    if (rows.length === 0) {
      var mobile = document.querySelector('ul.listInner, .STmobileColumn, .tabItem');
      return { ok: false, reason: mobile ? 'mobile_template' : 'form_not_found', rows: 0, blocks: 0 };
    }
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
    var sel = document.querySelector('#sporToto .STSelect select');
    if (!sel) return Promise.resolve(null);
    if (sel.value === '1') return Promise.resolve(true);
    setSelectValue(sel, 1);
    return sleep(200).then(function () { return sel.value === '1'; });
  }

  function clearAll() {
    all('#sporToto tbody.couponWrapper tr.couponItem input[type="checkbox"]:checked').forEach(function (e) { e.click(); });
    return sleep(100).then(function () { return all('#sporToto tbody.couponWrapper tr.couponItem input[type="checkbox"]:checked').length === 0; });
  }

  function state(b, masks) {
    var rows = rowsEl();
    if (rows.length !== ROWS) return false;
    for (var r = 0; r < ROWS; r++) {
      var want = signsOf(masks[r]);
      for (var s = 0; s < 3; s++) if (cell(rows[r], b, s).checked !== (want.indexOf(s) >= 0)) return false;
    }
    return true;
  }

  function setBlock(b, masks) {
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

  function readBack() { return { columns: footerValue('Kolon Adedi'), price: footerValue('Kupon Tutarı') }; }

  var ADAPTER = { blocks: BLOCKS, probe: probe, programNo: programNo, multiplier: multiplier, clear: clearAll, setBlock: setBlock, readBack: readBack };
