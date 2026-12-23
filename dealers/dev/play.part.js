  // ---- the user's own play (only in the scripts of dealers whose page tells of it) ----
  // withPlay adds window.__totoplan.play = { watch({columns}), state() }; both answer at once. After a fill the app calls
  // watch(), then asks state() again and again: what has become of the coupon that the user plays on the page. All of this
  // only reads the page: it clicks nothing, changes nothing and sends nothing. A dealer part gives PLAY:
  //   path                the path of the coupon form
  //   view()              'form' (the form is there to be filled), 'away' (another step in its place) or 'wait' (neither)
  //   columns()           the column count of the coupon on the page, or null
  //   shown(pressed)      what the page shows of a play now, {at, text}, or null; pressed: the user's press waits for its result
  //   answered()          optional: the same from the answer to the page's own request since forget(); it counts on every path
  //   forget()            optional: called by watch(): the answers so far belong to earlier coupons
  //   listen(onPress)     optional: called again and again while watching; onPress() reports the user's press of the play button
  // at is 'played', 'refused' (the dealer said no), 'unsure' (nobody can tell) or 'none' (the press came to nothing).

  function lowerTr(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim().toLocaleLowerCase('tr'); }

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

  // What a dialog says, without the labels of its buttons and links (max 400 characters); all of it when nothing else is left.
  function dialogText(el) {
    var parts = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (var n = walk.nextNode(); n; n = walk.nextNode()) {
      var label = n.parentElement.closest('button, a, [role="button"], .btn');
      if (!label || label === el || !el.contains(label)) parts.push(n.textContent);
    }
    // Between the texts of two elements stands a space, but not before a punctuation mark.
    return (parts.join(' ').replace(/\s+/g, ' ').replace(/ ([.,:;!?])/g, '$1').trim() || txt(el)).slice(0, 400);
  }

  function withPlay(api, A) {
    // The watched coupon: {columns, path, onPage, outcome, message}. onPage is the column count last read on the page.
    // A new document knows nothing of it.
    var play = null;
    // Nor does one that the browser brings back from its cache when the user goes back: it may have held an earlier coupon.
    window.addEventListener('pageshow', function (e) { if (e.persisted) play = null; });

    function read(fn, fallback) {
      try { return fn(); } catch (e) { return fallback; }
    }

    // "played" is final, and only "played" ends a doubt.
    function note(at, text) {
      if (play.outcome === 'played' || (play.outcome === 'unsure' && at !== 'played')) return;
      play.outcome = at === 'none' ? null : at;
      play.message = at === 'refused' || at === 'unsure' ? String(text || '').replace(/\s+/g, ' ').trim().slice(0, 400) || null : null;
    }

    // Looks at the page: gives its view and notes what has become of the watched coupon.
    function look() {
      var view = read(A.view, 'wait');
      if (!play) return view;
      // An emptied form says 0 columns: the count from before stays.
      play.onPage = read(A.columns, null) || play.onPage;
      if (view === 'form') play.path = location.pathname;
      // Another column count: the user plays another coupon.
      if (play.onPage != null && play.onPage !== play.columns) return view;
      var shown = location.pathname === play.path ? read(function () { return A.shown(play.outcome === 'pressed'); }, null) : null;
      var answer = A.answered ? read(A.answered, null) : null;
      var now = answer && answer.at === 'played' ? answer : shown || answer;
      if (now) note(now.at, now.text);
      return view;
    }

    function onPress() {
      if (!play) return;
      look();
      if (play.onPage != null && play.onPage !== play.columns) return;
      note('pressed');
      // Until the result is there every change of the page is looked at: a window can be gone before the app asks again.
      var changes = new MutationObserver(function () {
        if (play && play.outcome === 'pressed') look(); else changes.disconnect();
      });
      changes.observe(document.documentElement, { childList: true, subtree: true, attributes: true, characterData: true });
    }

    function listen() {
      if (A.listen) read(function () { A.listen(onPress); }, null);
    }

    api.play = {
      watch: function (coupon) {
        var columns = coupon && coupon.columns;
        if (typeof columns !== 'number' || !(columns > 0)) return { ok: false, reason: 'bad_coupon' };
        play = null;
        // A result that already shows belongs to an earlier coupon.
        if (read(function () { return A.shown(false); }, null)) return { ok: false, reason: 'unexpected_page' };
        if (A.forget) A.forget();
        play = { columns: columns, path: location.pathname, onPage: null, outcome: null, message: null };
        listen();
        return { ok: true };
      },
      state: function () {
        if (play) listen();
        var view = look();
        return {
          ok: true,
          view: view === 'wait' && location.pathname !== A.path ? 'away' : view,
          armed: !!play,
          outcome: play ? play.outcome : null,
          message: play ? play.message : null
        };
      }
    };
    return api;
  }
  // ---- end of the user's own play ----
