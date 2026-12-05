/* Hero: layout fit + animated terminal readouts.
   Both readouts are pure functions of time (render(t) -> text), so they never drift,
   cost almost nothing, and pause when the hero is offscreen. */
(function () {
  var bar = document.getElementById('topbar'), hero = document.querySelector('.hero'), txt = document.getElementById('herotxt');
  var L = document.getElementById('log-l'), R = document.getElementById('log-r');
  var h1 = document.querySelector('h1');
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- layout: hero fills the first screen; on wide screens the title sits at the height of the side readouts
  function fit() {
    var nb = bar.offsetHeight, vh = window.innerHeight;
    hero.style.height = Math.max(520, vh - nb) + 'px';
    txt.style.paddingBottom = nb + 'px';
    txt.style.transform = '';
    // wide screens: both side readouts start at the top edge of the PANTHEON title
    if (window.innerWidth > 1200 && h1) {
      var hr = h1.getBoundingClientRect(), top = hero.getBoundingClientRect().top, fs = parseFloat(getComputedStyle(h1).fontSize);
      var y = Math.round(hr.top - top + fs * 0.17 - 3);
      [L, R].forEach(function (el) { if (el) { el.style.transform = 'none'; el.style.top = y + 'px'; } });
    }
  }
  fit(); window.addEventListener('resize', fit);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);

  function esc(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
  function pad(s, n) { while (s.length < n) s += ' '; return s; }

  // ---- left readout: a task run typing itself out, then restarting
  var RUNS = [
    [['contract', 'accepted'], ['preflight', 'bug is live'], ['architecture', 'sound'], ['executor', 'proposing…', 'patch ready'], ['caesar', 'in scope'], ['trajan', 'verifying', '3 of 3 checks']],
    [['contract', 'accepted'], ['preflight', 'repro ok'], ['architecture', 'sound'], ['executor', 'proposing…', 'diff 14 lines'], ['caesar', 'in scope'], ['trajan', 'verifying', 'all green']]
  ];
  var STEP = 650, TYPE = 26, T0 = 420, HOLD = 3400, CELLS = 20, SPIN = ['|', '/', '—', '\\'];
  var runLen = T0 + 6 * STEP + 1000 + 900 + HOLD;
  function typed(s, t0, t) { var n = Math.max(0, Math.min(s.length, Math.floor((t - t0) / TYPE))); return n; }
  function renderL(t) {
    var run = Math.floor(t / runLen), rows = RUNS[run % RUNS.length]; t = t % runLen;
    var out = [], caret = (t % 900) < 450 ? '▌' : ' ', active = -1, i;
    var head = 'PANTHEON/BOX ........ UP', hn = typed(head, 0, t);
    out.push(esc(head.slice(0, hn)) + (hn < head.length ? caret : ''));
    for (i = 0; i < 6; i++) {
      var r = rows[i], start = T0 + i * STEP, label = pad(r[0], 15);
      var pending = r.length === 3, line = label + r[1];
      var tn = typed(line, start, t), done = tn >= line.length;
      var text = line.slice(0, tn), tail = '';
      if (done && pending) {
        var resolveAt = start + line.length * TYPE + 700;
        if (t < resolveAt) tail = ' ' + SPIN[Math.floor(t / 90) % 4];
        else text = label + r[2];
      }
      if (t < start) { out.push(''); continue; }
      var lastTyping = !done && tn > 0;
      out.push(esc(text) + tail + (lastTyping ? caret : ''));
    }
    // progress bar fills with the run, then a verdict line lands
    var p = Math.max(0, Math.min(1, (t - T0) / (6 * STEP + 700))), filled = Math.round(p * CELLS), bar = '';
    for (i = 0; i < CELLS; i++) bar += i < filled ? '▌' : '░';
    out.push(t >= T0 ? bar : '');
    var vStart = T0 + 6 * STEP + 1000, v = 'verdict        PASS', vn = typed(v, vStart, t);
    out.push(vn > 0 ? '<span style="color:#f2e4dc">' + esc(v.slice(0, vn)) + '</span>' + (vn < v.length ? caret : '') : '');
    out.push('<span style="color:#a88d86">illustrative · not a live log</span>');
    return out.join('\n');
  }

  // ---- right readout: a scan line walks the three roles; one line glitches now and then
  var RL = ['I   CAESAR · who writes', 'II  AURELIUS · design', 'III TRAJAN · works', '—————————————', 'RIGID IN CONTROL', 'FLEXIBLE IN EXECUTION'];
  var GL = '01#%/\\<>=+*';
  function scramble(s, k) { var o = ''; for (var i = 0; i < s.length; i++) { var c = s[i]; o += (c === ' ' || ((i * 7 + k) % 3 === 0)) ? c : GL[(i * 5 + k) % GL.length]; } return o; }
  function renderR(t) {
    var out = [], cyc = 6200, ct = t % cyc, act = ct < 3 * 780 ? Math.floor(ct / 780) : -1;
    var gi = Math.floor(t / 4300) % RL.length, gk = Math.floor(t / 60), glitch = (t % 4300) < 220 && gi !== 3;
    for (var i = 0; i < RL.length; i++) {
      var s = RL[i];
      if (glitch && i === gi) s = scramble(s, gk);
      s = esc(s);
      if (i === act) s = '<span style="color:#f2e4dc;text-shadow:0 0 8px rgba(255,59,48,.8)">' + s + '</span> <span style="color:#ff3b30">◂</span>';
      else if (i < 3) s = s + '  ';
      out.push(s);
    }
    return out.join('\n');
  }

  function paint(t) {
    if (!(t > 0)) t = 0;
    if (L) { var a = renderL(t); if (a !== L._last) { L.innerHTML = a; L._last = a; } }
    if (R) { var b = renderR(t); if (b !== R._last) { R.innerHTML = b; R._last = b; } }
  }

  if (reduce) { paint(T0 + 6 * STEP + 2400); return; }
  var visible = true, last = 0, start = performance.now();
  function tick(now) {
    if (!visible) return;
    if (now - last >= 40) { last = now; paint(now - start); }
    requestAnimationFrame(tick);
  }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (en) { var v = en[0].isIntersecting; if (v && !visible) { visible = true; requestAnimationFrame(tick); } visible = v; }, { threshold: 0 }).observe(hero);
  }
  paint(0); requestAnimationFrame(tick);
})();
