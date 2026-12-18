  // ---- shared helpers (copied into every dealer script, keep identical) ----
  var ROWS = 15;
  var COLUMN_PRICE = 10;
  var busy = false;

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  // Polls fn() every stepMs until it returns a truthy value or timeoutMs passes.
  function waitFor(fn, timeoutMs, stepMs) {
    var t0 = Date.now();
    stepMs = stepMs || 50;
    return new Promise(function (resolve) {
      (function tick() {
        var v = null;
        try { v = fn(); } catch (e) { v = null; }
        if (v) { resolve(v); return; }
        if (Date.now() - t0 >= timeoutMs) { resolve(null); return; }
        setTimeout(tick, stepMs);
      })();
    });
  }

  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function txt(el) { return el ? String(el.textContent || '').replace(/\s+/g, ' ').trim() : ''; }

  // Mask bit 1 = '1', bit 2 = 'X' or '0', bit 4 = '2'. Returns sign indexes 0..2.
  function signsOf(mask) {
    var a = [];
    if (mask & 1) a.push(0);
    if (mask & 2) a.push(1);
    if (mask & 4) a.push(2);
    return a;
  }

  // "1.234,00 TL" -> 1234. "80 TL" -> 80. "2.294.600,00" -> 2294600. Returns null if no number.
  function parseTl(s) {
    var m = String(s == null ? '' : s).match(/[0-9][0-9.,]*/);
    if (!m) return null;
    var t = m[0].replace(/[.,]+$/, '');
    if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.');
    else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, '');
    var n = parseFloat(t);
    return isFinite(n) ? n : null;
  }

  // Checks the shape of the coupon and returns {ok, blocks, columns, price} or {ok:false, reason}.
  function readCoupon(c, maxBlocks) {
    if (!c || typeof c !== 'object' || !Array.isArray(c.blocks)) return { ok: false, reason: 'bad_coupon' };
    if (c.blocks.length < 1 || c.blocks.length > maxBlocks) return { ok: false, reason: 'too_many_blocks' };
    var total = 0;
    for (var b = 0; b < c.blocks.length; b++) {
      var blk = c.blocks[b];
      if (!Array.isArray(blk) || blk.length !== ROWS) return { ok: false, reason: 'bad_coupon' };
      var cols = 1;
      for (var r = 0; r < ROWS; r++) {
        var m = blk[r];
        if (typeof m !== 'number' || m !== Math.floor(m) || m < 1 || m > 7) return { ok: false, reason: 'bad_coupon' };
        cols *= signsOf(m).length;
      }
      total += cols;
    }
    // The coupon's own column count and price must match what its blocks give. A wrong value is a bad coupon,
    // not a page problem.
    if (c.columns != null && c.columns !== total) return { ok: false, reason: 'bad_coupon' };
    if (c.price_try != null && !sameNumber(c.price_try, total * COLUMN_PRICE)) return { ok: false, reason: 'bad_coupon' };
    return { ok: true, blocks: c.blocks, columns: total, price: total * COLUMN_PRICE };
  }

  function sameNumber(a, b) { return a != null && b != null && Math.abs(a - b) < 0.005; }

  function setSelectValue(sel, value) {
    sel.value = String(value);
    sel.dispatchEvent(new Event('input', { bubbles: true }));
    sel.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // For text inputs: use the native setter so React and Vue notice the change.
  function setInputValue(inp, value) {
    var proto = Object.getPrototypeOf(inp);
    var desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && desc.set) desc.set.call(inp, String(value)); else inp.value = String(value);
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    inp.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // GET a public JSON the page itself already uses. No cookies are sent. Returns null on any problem.
  function getJson(url, timeoutMs) {
    return new Promise(function (resolve) {
      var done = false;
      var ctl = (typeof AbortController === 'function') ? new AbortController() : null;
      var timer = setTimeout(function () { if (!done) { done = true; if (ctl) ctl.abort(); resolve(null); } }, timeoutMs || 4000);
      try {
        fetch(url, { method: 'GET', credentials: 'omit', cache: 'no-store', signal: ctl ? ctl.signal : undefined })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (j) { if (!done) { done = true; clearTimeout(timer); resolve(j); } })
          .catch(function () { if (!done) { done = true; clearTimeout(timer); resolve(null); } });
      } catch (e) { done = true; clearTimeout(timer); resolve(null); }
    });
  }

  function guard(fn, failShape) {
    return function () {
      var args = arguments;
      return Promise.resolve().then(function () { return fn.apply(null, args); }).catch(function (e) {
        var o = failShape();
        o.ok = false; o.reason = 'exception'; o.message = String(e && e.message || e).slice(0, 200);
        return o;
      });
    };
  }
  // ---- end shared helpers ----

  // ---- shared flow. An adapter A gives the page-specific parts:
  //   A.blocks                 expected number of blocks on the page
  //   A.probe()                -> {ok, rows, blocks, reason?}      (self-test, no changes)
  //   A.programNo()            -> Promise of number or null
  //   A.multiplier()           -> Promise of true (is 1 now), false (cannot set), or null (no control)
  //   A.clear()                -> Promise of true when every block is empty
  //   A.setBlock(b, masks)     -> Promise of true when the block on the page equals masks
  //   A.readBack()             -> {columns, price} numbers or null
  function makeApi(A, version, dealer) {
    // program_checked is true only when the page's programme number was read AND the coupon carried one, so the two
    // were compared. page_program_no is the number read from the page (null if unknown). The app must warn the user
    // when program_checked is false. verified lists which page read-backs were compared ('price', 'columns').
    function failCheck() { return { ok: false, program_no: null, page_program_no: null, program_checked: false, rows: 0, blocks: 0 }; }
    function failFill() { return { ok: false, filled_blocks: 0, page_columns: null, page_price_try: null, page_program_no: null, program_checked: false, verified: [] }; }
    function cleanProg(n) { if (n == null) return null; n = Number(n); return isFinite(n) ? n : null; }

    function check() {
      var p = A.probe();
      if (!p.ok) return Promise.resolve({ ok: false, program_no: null, page_program_no: null, program_checked: false, rows: p.rows || 0, blocks: p.blocks || 0, reason: p.reason });
      return A.programNo().then(function (n) {
        var pn = cleanProg(n);
        return { ok: true, program_no: pn, page_program_no: pn, program_checked: pn != null, rows: p.rows, blocks: p.blocks };
      });
    }

    function clear() {
      var p = A.probe();
      if (!p.ok) return Promise.resolve({ ok: false, reason: p.reason });
      return A.clear().then(function (okc) { return okc ? { ok: true } : { ok: false, reason: 'clear_failed' }; });
    }

    function fill(coupon) {
      var res = failFill();
      var p = A.probe();
      if (!p.ok) { res.reason = p.reason; return Promise.resolve(res); }
      var v = readCoupon(coupon, A.blocks);
      if (!v.ok) { res.reason = v.reason; return Promise.resolve(res); }
      return A.programNo().then(function (prog) {
        var pageProg = cleanProg(prog), couponProg = cleanProg(coupon.program_no);
        res.page_program_no = pageProg;
        res.program_checked = pageProg != null && couponProg != null;
        if (res.program_checked && pageProg !== couponProg) { res.reason = 'program_mismatch'; return res; }
        if (coupon.require_program === true && !res.program_checked) { res.reason = 'program_unknown'; return res; }
        return A.multiplier().then(function (mok) {
          if (mok === false) { res.reason = 'multiplier_failed'; return res; }
          return A.clear().then(function (cok) {
            if (!cok) { res.reason = 'clear_failed'; return res; }
            var i = 0;
            function next() {
              if (i >= v.blocks.length) return Promise.resolve(true);
              var b = i++;
              return A.setBlock(b, v.blocks[b]).then(function (okb) {
                if (!okb) { res.reason = 'block_failed'; res.failed_block = b; return false; }
                res.filled_blocks = b + 1;
                return next();
              });
            }
            return next().then(function (allOk) {
              if (!allOk) return res;
              // Let the page settle, then read its own column count and price.
              return sleep(300).then(function () {
                return waitFor(function () {
                  var r = A.readBack();
                  return (r && sameNumber(r.price, v.price) && (r.columns == null || sameNumber(r.columns, v.columns))) ? r : null;
                }, 2500, 100);
              }).then(function () {
                var r = A.readBack() || { columns: null, price: null };
                res.page_columns = r.columns == null ? null : r.columns;
                res.page_price_try = r.price == null ? null : r.price;
                if (r.price == null && r.columns == null) { res.reason = 'no_readback'; return res; }
                if (r.price != null) res.verified.push('price');
                if (r.columns != null) res.verified.push('columns');
                var priceOk = r.price == null || sameNumber(r.price, v.price);
                var colsOk = r.columns == null || sameNumber(r.columns, v.columns);
                if (!priceOk || !colsOk) { res.reason = 'price_mismatch'; return res; }
                res.ok = true;
                return res;
              });
            });
          });
        });
      });
    }

    function once(fn, failShape) {
      var g = guard(fn, failShape);
      return function () {
        if (busy) { var o = failShape(); o.ok = false; o.reason = 'busy'; return Promise.resolve(o); }
        busy = true;
        var args = arguments;
        return g.apply(null, args).then(function (r) { busy = false; return r; }, function (e) { busy = false; throw e; });
      };
    }

    return {
      version: version,
      dealer: dealer,
      check: once(check, failCheck),
      clear: once(clear, function () { return { ok: false }; }),
      fill: once(fill, failFill)
    };
  }
  // ---- end shared flow ----
