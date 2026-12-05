/* Pantheon colonnade: a live wireframe corridor driven by scroll.
   Plain canvas 2D, no dependencies. Camera z follows scroll progress. */
(function () {
  var wrap = document.getElementById('corridor');
  if (!wrap) return;
  var cv = document.getElementById('corridor-canvas');
  var gl = null, ctx = null;
  try { gl = cv.getContext('webgl', { antialias: true, alpha: false, powerPreference: 'high-performance' }); } catch (e) { gl = null; }
  if (!gl) ctx = cv.getContext('2d', { alpha: false });
  var panels = Array.prototype.slice.call(wrap.querySelectorAll('[data-at]'));
  var depthEl = document.getElementById('corridor-depth');
  var barEl = document.getElementById('corridor-bar');
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- scene -----------------------------------------------------------
  var AISLE = 3.4, H = 6.2, STEP = 5, COUNT = 25, Z0 = 6, ZEND = Z0 + STEP * (COUNT - 1) + 14;
  var TRAVEL = ZEND - 16;           // camera travels 0..TRAVEL
  var VIEW = 78;                    // draw distance
  var segs = [];                    // static world segments: [x1,y1,z1,x2,y2,z2,weight]
  var LV = 0;                       // 1 = fine detail, dropped when far away
  function S(a, b, w) { segs.push([a[0], a[1], a[2], b[0], b[1], b[2], w || 1, LV]); }
  function ring(cx, cy, cz, r, n, plane, w) {
    var prev = null;
    for (var i = 0; i <= n; i++) {
      var t = i / n * Math.PI * 2, c = Math.cos(t) * r, s = Math.sin(t) * r;
      var p = plane === 'xz' ? [cx + c, cy, cz + s] : [cx + c, cy + s, cz];
      if (prev) S(prev, p, w); prev = p;
    }
  }
  function box(x1, y1, z1, x2, y2, z2, w) {
    var P = [[x1,y1,z1],[x2,y1,z1],[x2,y1,z2],[x1,y1,z2],[x1,y2,z1],[x2,y2,z1],[x2,y2,z2],[x1,y2,z2]];
    [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(function (e) { S(P[e[0]], P[e[1]], w); });
  }
  function column(cx, cz) {
    LV = 0;
    box(cx - .65, 0, cz - .65, cx + .65, .3, cz + .65, .8);
    ring(cx, .38, cz, .62, 14, 'xz', .8); LV = 1; ring(cx, .52, cz, .54, 12, 'xz', .8);
    var FL = 8, yb = .6, yt = 5.3, rb = .46, rt = .37;
    for (var k = 0; k < FL; k++) {
      var a = k / FL * Math.PI * 2; LV = (k % 4 === 0) ? 0 : 1;
      S([cx + Math.cos(a) * rb, yb, cz + Math.sin(a) * rb], [cx + Math.cos(a) * rt, yt, cz + Math.sin(a) * rt], .7);
    }
    LV = 0; ring(cx, yb, cz, rb, 14, 'xz', .8); ring(cx, yt, cz, rt, 14, 'xz', .8);
    LV = 1; ring(cx, 5.45, cz, .46, 12, 'xz', .8);
    [-1, 1].forEach(function (sx) { [-1, 1].forEach(function (sz) { ring(cx + sx * .52, 5.52, cz + sz * .56, .17, 8, 'xy', .9); }); });
    LV = 0; box(cx - .72, 5.62, cz - .72, cx + .72, 5.82, cz + .72, .9);
  }
  var cols = [];
  for (var i = 0; i < COUNT; i++) {
    var z = Z0 + i * STEP;
    cols.push(z);
    column(-AISLE, z); column(AISLE, z);
    // cross beam over the aisle
    S([-AISLE, 6.5, z], [AISLE, 6.5, z], 1); S([-AISLE, 5.85, z], [AISLE, 5.85, z], .6);
  }
  LV = 0;
  // long entablature + ceiling + floor lines (cut into STEP pieces so depth fade works)
  for (var z2 = Z0 - STEP; z2 < ZEND; z2 += STEP) {
    [-AISLE, AISLE].forEach(function (x) {
      [[5.85, -.6], [5.85, .6], [6.5, -.6], [6.5, .6]].forEach(function (p) { S([x + p[1], p[0], z2], [x + p[1], p[0], z2 + STEP], .9); });
    });
    [-AISLE * .5, 0, AISLE * .5].forEach(function (x) { S([x, 6.5, z2], [x, 6.5, z2 + STEP], .5); });
    [-AISLE * 1.4, -AISLE * .7, -AISLE * .35, 0, AISLE * .35, AISLE * .7, AISLE * 1.4].forEach(function (x) { S([x, 0, z2], [x, 0, z2 + STEP], .35); });
    S([-AISLE * 1.4, 0, z2], [AISLE * 1.4, 0, z2], .35);
  }
  // door at the end
  var DOOR = ZEND;
  S([-1.5, 0, DOOR], [-1.5, 4.2, DOOR], 1.4); S([1.5, 0, DOOR], [1.5, 4.2, DOOR], 1.4);
  S([-1.5, 4.2, DOOR], [1.5, 4.2, DOOR], 1.4);
  box(-AISLE - 1, 0, DOOR - 1.2, AISLE + 1, 6.5, DOOR, .5);

  segs.forEach(function (s) { s.zmin = Math.min(s[2], s[5]); s.zmax = Math.max(s[2], s[5]); });
  segs.sort(function (a, b) { return a.zmin - b.zmin; });
  var FADE = []; for (var fi = 0; fi <= 200; fi++) FADE.push(Math.pow(1 - fi / 200, 1.3));


  // ---- WebGL renderer: geometry is uploaded once, a frame is one camera update + two draws ----
  var G = null;
  function initGL() {
    function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; }
    function prog(vs, fs) { var p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p); return p; }
    var lines = prog(
      'attribute vec3 aPos; attribute vec2 aWL; uniform vec3 uCam; uniform vec2 uScale; uniform float uCy; varying float vA;' +
      'void main(){ vec3 p = aPos - uCam; float w = p.z;' +
      ' gl_Position = vec4(p.x * uScale.x, p.y * uScale.y + uCy * w, w - 0.5, w);' +
      ' float f = clamp(1.0 - max(w, 0.0) / ' + VIEW.toFixed(1) + ', 0.0, 1.0); float a = pow(f, 1.3) * aWL.x;' +
      ' if (aWL.y > 0.5 && w > 30.0) a = 0.0; vA = a; }',
      'precision mediump float; varying float vA; void main(){ float a = min(1.0, vA * 1.25); gl_FragColor = vec4(vec3(1.0, 0.28, 0.22) * a, a); }');
    var door = prog(
      'attribute vec2 aP; void main(){ gl_Position = vec4(aP, 0.0, 1.0); }',
      'precision mediump float; uniform vec4 uDoor; uniform float uHalo; uniform float uPulse;' +
      'void main(){ vec2 d = gl_FragCoord.xy - uDoor.xy; float r = length(d) / uHalo;' +
      ' float a = .55 * uPulse * exp(-r * 5.0); vec3 col = vec3(1.0, .23, .19) * a;' +
      ' if (abs(d.x) < uDoor.z && abs(d.y) < uDoor.w) { float da = .75 * uPulse; col = vec3(1.0, .35, .27) * da; a = da; }' +
      ' gl_FragColor = vec4(col, a); }');
    // geometry
    var n = segs.length, data = new Float32Array(n * 2 * 5);
    for (var i = 0; i < n; i++) {
      var s = segs[i], o = i * 10;
      data[o] = s[0]; data[o + 1] = s[1]; data[o + 2] = s[2]; data[o + 3] = s[6]; data[o + 4] = s[7];
      data[o + 5] = s[3]; data[o + 6] = s[4]; data[o + 7] = s[5]; data[o + 8] = s[6]; data[o + 9] = s[7];
    }
    var vb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    var qb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, qb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    G = { lines: lines, door: door, vb: vb, qb: qb, n: n * 2,
      aPos: gl.getAttribLocation(lines, 'aPos'), aWL: gl.getAttribLocation(lines, 'aWL'), aP: gl.getAttribLocation(door, 'aP'),
      uCam: gl.getUniformLocation(lines, 'uCam'), uScale: gl.getUniformLocation(lines, 'uScale'), uCy: gl.getUniformLocation(lines, 'uCy'),
      uDoor: gl.getUniformLocation(door, 'uDoor'), uHalo: gl.getUniformLocation(door, 'uHalo'), uPulse: gl.getUniformLocation(door, 'uPulse') };
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }
  function frameGL() {
    var camX = mx * .5, camY = 1.7 + Math.sin(time * .0011) * .03 + Math.sin(camZ * 1.3) * .015;
    gl.viewport(0, 0, cv.width, cv.height);
    gl.clearColor(5 / 255, 2 / 255, 3 / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    var dz = DOOR - camZ;
    if (dz > .25) {
      var cx0 = W / 2, cy0 = Hh * .54;
      var dxp = cx0 + (0 - camX) / dz * F, dyp = cy0 - (2.1 - camY) / dz * F, dw = 1.5 / dz * F, dh = 2.1 / dz * F;
      var p = Math.min(1, Math.max(0, 1 - dz / 90)), pulse = .85 + .15 * Math.sin(time * .003);
      gl.useProgram(G.door); gl.bindBuffer(gl.ARRAY_BUFFER, G.qb);
      gl.enableVertexAttribArray(G.aP); gl.vertexAttribPointer(G.aP, 2, gl.FLOAT, false, 0, 0);
      gl.uniform4f(G.uDoor, dxp * dpr, (Hh - dyp) * dpr, dw * dpr, dh * dpr);
      gl.uniform1f(G.uHalo, Math.max(dw, dh) * (3 + 6 * p) * dpr); gl.uniform1f(G.uPulse, pulse);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    gl.useProgram(G.lines); gl.bindBuffer(gl.ARRAY_BUFFER, G.vb);
    gl.enableVertexAttribArray(G.aPos); gl.vertexAttribPointer(G.aPos, 3, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(G.aWL); gl.vertexAttribPointer(G.aWL, 2, gl.FLOAT, false, 20, 12);
    gl.uniform3f(G.uCam, camX, camY, camZ); gl.uniform2f(G.uScale, 2 * F / W, 2 * F / Hh); gl.uniform1f(G.uCy, -.08);
    gl.drawArrays(gl.LINES, 0, G.n);
  }

  // ---- render ----------------------------------------------------------
  var W = 0, Hh = 0, dpr = 1, F = 1;
  var quality = Math.min(window.devicePixelRatio || 1, 1.25);   // render scale, lowered automatically if frames are slow
  function resize() {
    dpr = quality;
    var r = cv.getBoundingClientRect();
    W = r.width; Hh = r.height;
    cv.width = Math.round(W * dpr); cv.height = Math.round(Hh * dpr);
    F = 0.5 * Math.max(Hh, W * .78) / Math.tan(31 * Math.PI / 180);
  }
  var NB = 14;
  var camZ = 0, targetZ = 0, mx = 0, tmx = 0, time = 0;

  function frame() {
    if (gl) return frameGL();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.fillStyle = '#050203'; ctx.fillRect(0, 0, W, Hh);
    var cx0 = W / 2, cy0 = Hh * .54;
    var camX = mx * .5, camY = 1.7 + Math.sin(time * .0011) * .03 + Math.sin(camZ * 1.3) * .015;
    var near = .25;

    // door glow (behind lines)
    var dz = DOOR - camZ;
    if (dz > near) {
      var dxp = cx0 + (0 - camX) / dz * F, dyp = cy0 - (2.1 - camY) / dz * F, dw = 1.5 / dz * F, dh = 2.1 / dz * F;
      var p = Math.min(1, Math.max(0, 1 - dz / 90)), pulse = .85 + .15 * Math.sin(time * .003);
      var g = ctx.createRadialGradient(dxp, dyp, 0, dxp, dyp, Math.max(dw, dh) * (3 + 6 * p));
      g.addColorStop(0, 'rgba(255,59,48,' + (.55 * pulse) + ')'); g.addColorStop(.25, 'rgba(255,59,48,.18)'); g.addColorStop(1, 'rgba(255,59,48,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, Hh);
      ctx.fillStyle = 'rgba(255,90,70,' + (.75 * pulse) + ')'; ctx.fillRect(dxp - dw, dyp - dh, dw * 2, dh * 2);
    }

    ctx.globalCompositeOperation = 'source-over';
    ctx.lineCap = 'round';
    // buckets by alpha: [pass][bucket] -> path coords
    var buckets = [], b;
    for (b = 0; b < NB * 2; b++) buckets.push([]);
    function emit(ax, ay, az, bx, by, bz, w, lvl) {
      var za = az - camZ, zb = bz - camZ;
      if (za < near && zb < near) return;
      var ya = ay, yb2 = by;
      var ux = ax - camX, vx = bx - camX, uy = ya - camY, vy = yb2 - camY;
      if (za < near) { var t = (near - za) / (zb - za); ux += (vx - ux) * t; uy += (vy - uy) * t; za = near; }
      else if (zb < near) { var t2 = (near - zb) / (za - zb); vx += (ux - vx) * t2; vy += (uy - vy) * t2; zb = near; }
      var zm = (za + zb) * .5; if (zm > VIEW || (lvl && zm > 30)) return;
      var fade = FADE[(zm / VIEW * 200) | 0] * w;
      var bi = Math.min(NB - 1, Math.floor(fade * NB)); if (bi < 0) return;
      var x1 = cx0 + ux / za * F, y1 = cy0 - uy / za * F, x2 = cx0 + vx / zb * F, y2 = cy0 - vy / zb * F;
      if ((x1 < -50 && x2 < -50) || (x1 > W + 50 && x2 > W + 50)) return;
      buckets[bi].push(x1, y1, x2, y2);
    }
    var lo = 0, hi = segs.length, lim = camZ - 6;
    while (lo < hi) { var mid = (lo + hi) >> 1; if (segs[mid].zmin < lim) lo = mid + 1; else hi = mid; }
    for (var i2 = lo; i2 < segs.length; i2++) {
      var s = segs[i2];
      if (s.zmin - camZ > VIEW) break;
      if (s.zmax - camZ < near) continue;
      emit(s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]);
    }
    for (b = 0; b < NB; b++) {
      var arr = buckets[b]; if (!arr.length) continue;
      var a = (b + .5) / NB;
      ctx.beginPath();
      for (var k = 0; k < arr.length; k += 4) { ctx.moveTo(arr[k], arr[k + 1]); ctx.lineTo(arr[k + 2], arr[k + 3]); }
      ctx.strokeStyle = 'rgba(255,70,55,' + Math.min(1, a * .95).toFixed(3) + ')'; ctx.lineWidth = 1; ctx.stroke();
    }
  }

  // ---- scroll + panels --------------------------------------------------
  var progress = 0;
  function readScroll() {
    var r = wrap.getBoundingClientRect();
    var total = r.height - window.innerHeight;
    progress = total > 0 ? Math.min(1, Math.max(0, -r.top / total)) : 0;
    targetZ = progress * TRAVEL;
  }
  function updatePanels() {
    var p = TRAVEL ? camZ / TRAVEL : 0;
    panels.forEach(function (el) {
      var at = parseFloat(el.getAttribute('data-at')), span = parseFloat(el.getAttribute('data-span') || '.09');
      var d = Math.abs(p - at) / span, o = d >= 1 ? 0 : (d < .55 ? 1 : 1 - (d - .55) / .45);
      el.style.opacity = o.toFixed(3);
      el.style.transform = 'translateY(' + ((p < at ? 1 : -1) * (1 - o) * 26).toFixed(1) + 'px)';
      el.style.pointerEvents = o > .6 ? 'auto' : 'none';
      el.style.visibility = o < .01 ? 'hidden' : 'visible';
    });
    if (depthEl) depthEl.textContent = String(Math.round(camZ)).padStart(3, '0') + ' m';
    if (barEl) barEl.style.transform = 'scaleY(' + p.toFixed(4) + ')';
    if (typeof paintDots === 'function') paintDots(p);
  }

  var running = false, visible = true, lastTs = 0, slow = 0, fast = 0;
  function loop(ts) {
    readScroll();
    if (!visible) { running = false; lastTs = 0; return; }
    var dt = lastTs ? Math.min(64, ts - lastTs) : 16; lastTs = ts; time = ts || 0;
    // frame-rate independent smoothing (same feel at 60 and 120 Hz)
    var k = reduce ? 1 : 1 - Math.pow(1 - .09, dt / 16.67);
    camZ += (targetZ - camZ) * k;
    mx += (tmx - mx) * (1 - Math.pow(1 - .06, dt / 16.67));
    frame(); updatePanels();
    // quality governor: if frames keep taking >24 ms, render fewer pixels
    if (dt > 24) { slow++; fast = 0; } else { fast++; slow = Math.max(0, slow - 1); }
    if (slow > 12 && quality > .6) { quality = Math.max(.6, quality - .2); slow = 0; resize(); }
    var moving = Math.abs(targetZ - camZ) > .01 || Math.abs(tmx - mx) > .001;
    if (visible && moving) requestAnimationFrame(loop); else { running = false; lastTs = 0; }
  }
  function kick() { if (!running) { running = true; requestAnimationFrame(loop); } }

  window.addEventListener('scroll', kick, { passive: true });
  window.addEventListener('resize', function () { resize(); readScroll(); kick(); });
  window.addEventListener('pointermove', function (e) { if (!visible) return; tmx = (e.clientX / window.innerWidth - .5) * 2; kick(); }, { passive: true });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (en) { visible = en[0].isIntersecting; if (visible) kick(); }, { rootMargin: '100px' }).observe(wrap);
  }

  // ---- stepped scrolling: inside the corridor one gesture moves to the next station ----
  var stops = [0].concat(panels.map(function (el) { return parseFloat(el.getAttribute('data-at')); }).filter(function (a) { return a > .05; })).sort(function (a, b) { return a - b; });
  var animating = false, endT = 0, lastWheel = 0, wasPinned = false;
  function pinned() { var r = wrap.getBoundingClientRect(); return r.top <= 2 && r.bottom >= window.innerHeight - 2; }
  function curP() { var r = wrap.getBoundingClientRect(), total = r.height - window.innerHeight; return total > 0 ? Math.min(1, Math.max(0, -r.top / total)) : 0; }
  function yFor(p) { var r = wrap.getBoundingClientRect(); return r.top + window.scrollY + p * (r.height - window.innerHeight); }
  function nextStop(dir) {
    var p = curP(), i;
    if (dir > 0) { for (i = 0; i < stops.length; i++) if (stops[i] > p + .012) return stops[i]; }
    else { for (i = stops.length - 1; i >= 0; i--) if (stops[i] < p - .012) return stops[i]; }
    return null;                       // no further station: let the page scroll on
  }
  function goTo(p) {
    var y0 = window.scrollY, y1 = yFor(p), t0 = performance.now(), dur = reduce ? 200 : 950;
    animating = true;
    (function step(now) {
      var t = Math.min(1, (now - t0) / dur), e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      window.scrollTo(0, y0 + (y1 - y0) * e);
      if (t < 1) requestAnimationFrame(step); else { animating = false; endT = performance.now(); lastWheel = endT; }
    })(t0);
  }
  var dotsEl = document.getElementById('corridor-dots'), dots = [];
  if (dotsEl) stops.forEach(function (s, i) {
    var b = document.createElement('button'); b.type = 'button'; b.setAttribute('aria-label', 'Go to station ' + (i + 1));
    b.style.cssText = 'width:14px;height:14px;padding:0;border:1px solid #ff3b30;background:#050203;border-radius:0;transform:rotate(45deg);cursor:pointer;transition:background .25s,box-shadow .25s';
    b.addEventListener('click', function () { if (!animating) goTo(s); });
    dotsEl.appendChild(b); dots.push(b);
  });
  function paintDots(p) {
    var best = 0, bd = 9; stops.forEach(function (s, i) { var d = Math.abs(s - p); if (d < bd) { bd = d; best = i; } });
    dots.forEach(function (b, i) { var on = i === best; b.style.background = on ? '#ff3b30' : '#050203'; b.style.boxShadow = on ? '0 0 12px #ff3b30' : 'none'; });
  }
  window.addEventListener('wheel', function (e) {
    if (e.ctrlKey || !e.deltaY) return;
    if (!animating && !pinned()) return;
    var now = performance.now(), dir = e.deltaY > 0 ? 1 : -1;
    if (animating) { e.preventDefault(); lastWheel = now; return; }
    var quiet = now - lastWheel > 140, settling = !quiet && now - endT < 1500;
    lastWheel = now;
    if (settling) { e.preventDefault(); return; }          // swallow trackpad inertia after a step
    var tgt = nextStop(dir);
    if (tgt === null) return;                              // leaving the corridor: native scroll
    e.preventDefault();
    if (Math.abs(e.deltaY) < 4) return;
    goTo(tgt);
  }, { passive: false });
  var ty = 0, stepped = false;
  window.addEventListener('touchstart', function (e) { ty = e.touches[0].clientY; stepped = false; }, { passive: true });
  window.addEventListener('touchmove', function (e) {
    if (!animating && !pinned()) return;
    var dy = ty - e.touches[0].clientY;
    if (animating || stepped) { if (e.cancelable) e.preventDefault(); return; }
    if (Math.abs(dy) < 6) return;
    var tgt = nextStop(dy > 0 ? 1 : -1);
    if (tgt === null) return;
    if (e.cancelable) e.preventDefault();
    if (Math.abs(dy) > 36) { stepped = true; goTo(tgt); }
  }, { passive: false });
  window.addEventListener('keydown', function (e) {
    var t = e.target && e.target.tagName; if (t === 'INPUT' || t === 'TEXTAREA' || t === 'SELECT' || e.metaKey || e.ctrlKey || e.altKey) return;
    var dir = (e.key === 'ArrowDown' || e.key === 'PageDown' || (e.key === ' ' && !e.shiftKey)) ? 1 : (e.key === 'ArrowUp' || e.key === 'PageUp' || (e.key === ' ' && e.shiftKey)) ? -1 : 0;
    if (!dir || (!animating && !pinned())) return;
    if (animating) { e.preventDefault(); return; }
    var tgt = nextStop(dir); if (tgt === null) return;
    e.preventDefault(); goTo(tgt);
  });
  window.addEventListener('scroll', function () {        // arriving by normal scrolling: ignore the momentum that carried us in
    var pn = pinned(); if (pn && !wasPinned && !animating) { endT = performance.now(); lastWheel = endT; } wasPinned = pn;
  }, { passive: true });

  if (gl) initGL();
  resize(); readScroll(); camZ = targetZ; kick();
})();
