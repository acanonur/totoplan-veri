  // ---- automatic saving (only in the scripts of dealers that save coupons) ----
  // A dealer part gives AUTOSAVE; withAutosave adds window.__totoplan.autosave. Every click made here goes through
  // safeClick, and nothing runs until one of the functions is called. The same object watches whether the coupon the
  // user confirms is played: that only reads.
  var BLOCKED_WORDS = /oyna|onayla|devam|öde|para yat[ıi]r|sat[ıi]n al/;
  var BLOCKED_CLASSES = ['btn-play', 'STPlayBtn'];

  function lowerTr(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').toLocaleLowerCase('tr'); }

  function blockedText(s) {
    return BLOCKED_WORDS.test(lowerTr(s)) || BLOCKED_WORDS.test(String(s == null ? '' : s).replace(/\s+/g, ' ').toLowerCase());
  }

  function hasBlockedClass(el) {
    return BLOCKED_CLASSES.some(function (c) { return el.classList.contains(c); });
  }

  // True when the element, or a button-like ancestor up to 3 levels, looks like a play, confirm or payment control,
  // or sits inside the dealer's login dialog.
  function isUnsafe(el) {
    if (el.closest('#m-login')) return true;
    var e = el;
    for (var up = 0; e && up <= 3; up++, e = e.parentElement) {
      if (hasBlockedClass(e)) return true;
      if (up > 0 && !e.matches('button, a, [role="button"]')) continue;
      var words = [e.textContent, e.getAttribute('title'), e.getAttribute('aria-label'), e.getAttribute('value')];
      if (words.some(blockedText)) return true;
    }
    return false;
  }

  // The only click of the automatic saving. Returns false (reason unsafe_button) without clicking.
  function safeClick(el) {
    if (!el || isUnsafe(el)) return false;
    el.click();
    return true;
  }

  // Resolves with the first truthy fn(), or null after timeoutMs. Watches the DOM and also looks every 250 ms.
  function waitDom(fn, timeoutMs) {
    return new Promise(function (resolve) {
      var done = false, obs = null, poll = null, limit = null;
      function finish(v) {
        if (done) return;
        done = true;
        if (obs) obs.disconnect();
        clearInterval(poll);
        clearTimeout(limit);
        resolve(v);
      }
      function look() {
        if (done) return;
        var v = null;
        try { v = fn(); } catch (e) { v = null; }
        if (v) finish(v);
      }
      obs = new MutationObserver(look);
      obs.observe(document.documentElement, { childList: true, subtree: true, attributes: true, characterData: true });
      poll = setInterval(look, 250);
      limit = setTimeout(function () { look(); finish(null); }, timeoutMs);
      look();
    });
  }

  function visible(el) {
    if (!el || !el.isConnected || !el.getClientRects().length) return false;
    var s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    var b = el.getBoundingClientRect();
    return b.width > 0 && b.height > 0;
  }

  // The deepest visible element among els and inside them whose text says re, or null. A hidden one never speaks.
  function saying(els, re) {
    function says(e) { return re.test(lowerTr(e.textContent)); }
    for (var i = 0; i < els.length; i++) {
      if (!says(els[i])) continue;
      var found = [els[i]].concat(all('*', els[i])).filter(function (e) {
        return says(e) && !Array.prototype.some.call(e.children, says) && visible(e);
      })[0];
      if (found) return found;
    }
    return null;
  }

  // Visible dialog-like elements that have text: by role or class name, and large fixed overlays.
  function dialogEls() {
    var out = [];
    var main = document.getElementById('sportoto-snapshot');
    function add(el) {
      if (!el || el === document.body || el === document.documentElement || out.indexOf(el) >= 0) return;
      if (main && el.contains(main)) return;
      if (visible(el) && txt(el)) out.push(el);
    }
    all('[role="dialog"], [aria-modal="true"], [class*="modal"], [class*="Modal"], [class*="popup"], [class*="Popup"]').forEach(add);
    var fixed = all('body > *, body > * > *');
    var mid = document.elementFromPoint(window.innerWidth / 2, window.innerHeight / 2);
    while (mid && mid !== document.body) { fixed.push(mid); mid = mid.parentElement; }
    fixed.forEach(function (el) {
      if (getComputedStyle(el).position !== 'fixed') return;
      var b = el.getBoundingClientRect();
      if (b.width * b.height >= window.innerWidth * window.innerHeight * 0.4) add(el);
    });
    return out;
  }

  // What a dialog says, without the labels of its buttons and links (max 200 characters); all of it when nothing else is left.
  function dialogText(el) {
    var parts = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (var n = walk.nextNode(); n; n = walk.nextNode()) {
      var label = n.parentElement.closest('button, a, [role="button"], .btn');
      if (!label || label === el || !el.contains(label)) parts.push(n.textContent);
    }
    // Between the texts of two elements stands a space, but not before a punctuation mark.
    return (parts.join(' ').replace(/\s+/g, ' ').replace(/ ([.,:;!?])/g, '$1').trim() || txt(el)).slice(0, 200);
  }

  // Notes when each dialog that was not there at the start first showed. look() gives those on the screen now, in that order.
  function watchDialogs() {
    var before = dialogEls(), seen = [];
    return {
      look: function () {
        var now = dialogEls().filter(function (e) { return before.indexOf(e) < 0; });
        now.forEach(function (e) {
          if (!seen.some(function (d) { return d.el === e; })) seen.push({ el: e, at: Date.now() });
        });
        return seen.filter(function (d) { return now.indexOf(d.el) >= 0; });
      }
    };
  }

  // Watches the button find() gives, from before it is pressed: a dealer's page keeps it disabled while its request runs.
  // A new element in its place is followed. over() is when it was enabled again, once that is SETTLE_MS ago, else 0.
  var SETTLE_MS = 1000;
  function watchRequest(find) {
    var followed = [find()], wasDisabled = false, endedAt = 0;
    function look(records) {
      var b = find();
      if (b && followed.indexOf(b) < 0) followed.push(b);
      // A change of "disabled" means it was disabled before or after it, however short that lasted.
      if (records.some(function (r) { return r.type === 'attributes' && followed.indexOf(r.target) >= 0; })) wasDisabled = true;
      if (!b) return;
      if (b.disabled) { wasDisabled = true; endedAt = 0; } else if (wasDisabled && !endedAt) endedAt = Date.now();
    }
    var obs = new MutationObserver(look);
    obs.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    return {
      over: function () {
        look(obs.takeRecords());
        return endedAt && Date.now() - endedAt >= SETTLE_MS ? endedAt : 0;
      },
      stop: function () { obs.disconnect(); }
    };
  }

  // The dialogs that came with the end of the page's own request; earlier ones were opened by something else.
  var SAME_MOMENT_MS = 500;
  function dialogsOfRequest(shown, endedAt) {
    return endedAt ? shown.filter(function (d) { return d.at >= endedAt - SAME_MOMENT_MS; }) : [];
  }

  // Buttons of a dealer control bar, as "title/text", for diag().
  function buttonNames(sel) {
    return all(sel).slice(0, 8).map(function (e) {
      return ((e.getAttribute('title') || '') + '/' + txt(e)).slice(0, 40);
    });
  }

  function withAutosave(api, A) {
    var current = null; // the running operation: {cancelled, pressed, done}

    function shape(step, extra) {
      var o = { ok: false };
      if (step) o.step = step;
      for (var k in extra) o[k] = extra[k];
      return o;
    }

    // Runs fn(run) alone. fail(run, reason, message) builds the answer when it cannot run or throws.
    function exclusive(fn, fail) {
      return function (arg) {
        var run = { cancelled: false, pressed: false, done: null };
        if (busy) return Promise.resolve(fail(null, 'busy'));
        busy = true;
        current = run;
        run.tap = function (el) { return !run.cancelled && safeClick(el); };
        run.refusal = function () { return run.cancelled ? 'user_stop' : 'unsafe_button'; };
        run.wait = function (f, ms) {
          return waitDom(function () { return run.cancelled ? 'cancelled' : f(); }, ms)
            .then(function (v) { return run.cancelled ? null : v; });
        };
        run.done = Promise.resolve().then(function () { return run.cancelled ? fail(run, 'user_stop') : fn(run, arg); }).catch(function (e) {
          return fail(run, 'exception', String(e && e.message || e).slice(0, 200));
        }).then(function (r) {
          busy = false;
          current = null;
          return r;
        });
        return run.done;
      };
    }

    function failPrepare(run, reason, message) {
      var o = shape('open', { reason: reason });
      if (message) o.message = message;
      return o;
    }
    // certain is true only when this call is known not to have saved anything (nothing was pressed).
    function failConfirm(run, reason, message) {
      var o = shape('confirm', { reason: reason, certain: !!run && !run.pressed });
      if (message) o.message = message;
      return o;
    }
    function failPlain(run, reason) { return { ok: false, reason: reason }; }
    function failNext(run, reason) { return { ok: false, reload: false, reason: reason }; }

    function read(fn, fallback) {
      try { return fn(); } catch (e) { return fallback; }
    }

    // ---- the user's own play ----
    // Set by watch() for the coupon now on the page: {path, outcome, message}. A new document knows nothing of it.
    var play = null;

    function oneLine(s) { return String(s || '').replace(/\s+/g, ' ').trim().slice(0, 200) || null; }

    // What became of a play: {at: 'played'}, {at: 'unknown', text} or null. A.outcome() reads the page as it is now,
    // A.answered() the page's own answer since watch(). While watching, the result is kept: "played" is final.
    function look() {
      var shown = read(A.outcome, null);
      if (!play) return shown;
      // On another path the form was left: only the page's own answer still speaks of this play.
      var moved = location.pathname !== play.path;
      var here = moved ? null : shown, answer = A.answered ? read(A.answered, null) : null;
      var now = answer && answer.at === 'played' ? answer : here && here.at === 'played' ? here : here || answer;
      if (now && play.outcome !== 'played') {
        play.outcome = now.at;
        play.message = now.at === 'unknown' ? oneLine(now.text) || play.message : null;
      }
      if (!play.outcome && moved) {
        play = null;
        return shown;
      }
      return play.outcome ? { at: play.outcome, text: play.message } : null;
    }

    // Called with the filled form on the screen, before the user takes over.
    function startWatching() {
      play = null;
      if (read(A.login, 'unknown') === 'out') return { ok: false, reason: 'logged_out' };
      var view = read(A.view, 'other');
      if (view === 'dialog') return { ok: false, reason: 'dialog' };
      if (view !== 'form') return { ok: false, reason: 'form_not_found' };
      // A result that already shows belongs to an earlier coupon.
      if (read(A.outcome, null)) return { ok: false, reason: 'unexpected_page' };
      if (A.listen) A.listen();
      play = { path: location.pathname, outcome: null, message: null };
      return { ok: true };
    }
    // ---- end of the user's own play ----

    function state() {
      var seen = read(look, null);
      return Promise.resolve({
        ok: true,
        login: read(A.login, 'unknown'),
        view: read(A.view, 'other'),
        checked: read(A.checked, null),
        armed: !!play,
        outcome: seen ? seen.at : null,
        message: seen && seen.at === 'unknown' ? oneLine(seen.text) : null
      });
    }

    var cleanUp = exclusive(function (run) { return A.abort(run); }, failPlain);

    // Stops a running operation (it clicks nothing more), then closes what we opened.
    var aborting = null;
    function abort() {
      if (aborting) return aborting;
      var running = current;
      if (running) running.cancelled = true;
      // reload: the page may still open a save step by itself, so the app has to load it again.
      function closed(r) { aborting = null; return r && r.reload ? { ok: true, reload: true } : { ok: true }; }
      aborting = Promise.resolve(running && running.done).then(cleanUp).then(closed, closed);
      return aborting;
    }

    // Read-only, so it also answers while another operation hangs.
    function diag() {
      var parts = read(A.parts, { has: {}, buttons: [], dialogs: [] });
      var has = Object.keys(parts.has).map(function (k) { return k + '=' + (parts.has[k] ? 'y' : 'n'); }).join(' ');
      var seen = read(look, null);
      var text = [
        api.dealer + '-' + api.version + ' ' + location.pathname,
        'login=' + read(A.login, 'unknown') + ' view=' + read(A.view, 'other'),
        'armed=' + (play ? 'y' : 'n') + ' outcome=' + (seen ? seen.at : 'none'),
        has,
        'buttons: ' + parts.buttons.join(' | '),
        'dialogs: ' + parts.dialogs.join(' | ').slice(0, 160)
      ].join('\n');
      return Promise.resolve({ ok: true, text: text.replace(/\d/g, '#') });
    }

    api.autosave = {
      state: state,
      openLogin: exclusive(function (run) { return A.openLogin(run); }, failPlain),
      prepare: exclusive(function (run, c) {
        if (!c || typeof c.name !== 'string' || !c.name || typeof c.price_try !== 'number' || typeof c.block_count !== 'number') {
          return failPrepare(run, 'bad_coupon');
        }
        return A.prepare(run, c);
      }, failPrepare),
      confirm: exclusive(function (run, c) {
        if (!c || typeof c.name !== 'string' || !c.name) return failConfirm(run, 'name_failed');
        return A.confirm(run, c);
      }, failConfirm),
      next: exclusive(function (run) { return A.next(run); }, failNext),
      abort: abort,
      watch: exclusive(startWatching, failPlain),
      diag: diag
    };
    return api;
  }
  // ---- end automatic saving ----
