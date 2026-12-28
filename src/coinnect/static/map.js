/* Coinnect route map: draws the routes of the quote already on the page. No library, no requests of its own.
   Countries sit where they are (map-data.js); digital money has no country, so its stations float in a layer beside the line A-B.
   window.CoinnectMap.draw({ svg, stage, fit, from, to, routes, chosen, live, labels, animate, onPick }) */
(function () {
  var NS = 'http://www.w3.org/2000/svg', DATA = window.CoinnectMapData || { land: {}, cur: {} };
  var CRYPTO = /^(USDT|USDC|DAI|BTC|ETH|SOL|XRP|XLM|BNB|TRX|LTC|USDE|PYUSD|FDUSD|TUSD|EURC)$/;
  var reduce = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var last = null, raf = 0, landKey = '';

  function el(name, at, parent) { var e = document.createElementNS(NS, name); for (var k in at) e.setAttribute(k, at[k]); if (parent) parent.appendChild(e); return e; }
  function kindOf(via, routeKind) { return routeKind !== 'crypto' ? 'app' : /p2p|Yadio/i.test(via || '') ? 'p2p' : 'crypto'; }
  function f1(n) { return n.toFixed(1); }

  // ---- geometry ----
  function rounded(pts, r) {
    var d = 'M' + f1(pts[0][0]) + ' ' + f1(pts[0][1]);
    for (var i = 1; i < pts.length - 1; i++) {
      var p = pts[i - 1], c = pts[i], n = pts[i + 1], a = Math.hypot(c[0] - p[0], c[1] - p[1]) || 1, b = Math.hypot(n[0] - c[0], n[1] - c[1]) || 1;
      var ra = Math.min(r, a / 2), rb = Math.min(r, b / 2);
      d += 'L' + f1(c[0] + (p[0] - c[0]) * ra / a) + ' ' + f1(c[1] + (p[1] - c[1]) * ra / a) + 'Q' + f1(c[0]) + ' ' + f1(c[1]) + ' ' + f1(c[0] + (n[0] - c[0]) * rb / b) + ' ' + f1(c[1] + (n[1] - c[1]) * rb / b);
    }
    var e = pts[pts.length - 1]; return d + 'L' + f1(e[0]) + ' ' + f1(e[1]);
  }
  // one track between two stations, pushed sideways so parallel venues read as parallel lines
  function track(P, Q, off) {
    var dx = Q[0] - P[0], dy = Q[1] - P[1], L = Math.hypot(dx, dy) || 1, u = [dx / L, dy / L], n = [u[1], -u[0]], c = Math.min(L * 0.3, 18 + Math.abs(off) * 0.9);
    if (Math.abs(off) < 0.5) return [P, Q];
    return [P, [P[0] + u[0] * c + n[0] * off, P[1] + u[1] * c + n[1] * off], [Q[0] - u[0] * c + n[0] * off, Q[1] - u[1] * c + n[1] * off], Q];
  }
  function segDist(p, a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1], t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }

  function layout(o) {
    var sb = o.stage.getBoundingClientRect(), fb = o.fit.getBoundingClientRect();
    var W = Math.round(sb.width), H = Math.round(sb.height), z = { x: fb.left - sb.left, y: fb.top - sb.top, w: fb.width, h: fb.height };
    var ca = DATA.cur[o.from], cb = DATA.cur[o.to], geo = !!(ca && cb && o.from !== o.to);
    var A, B, view = null, narrow = z.w < 560;
    if (geo) {
      var a = ca.p.slice(), b = cb.p.slice();
      if (b[0] - a[0] > 180) b[0] -= 360; else if (a[0] - b[0] > 180) b[0] += 360;
      var lat0 = (a[1] + b[1]) / 2, kx = Math.max(0.45, Math.cos(lat0 * Math.PI / 180)), dx = (b[0] - a[0]) * kx, dy = a[1] - b[1];
      var flat = Math.abs(dx) >= Math.abs(dy);
      var k = Math.min(z.w * (flat ? (narrow ? 0.68 : 0.66) : 0.42) / Math.max(Math.abs(dx), 0.1), z.h * (flat ? 0.46 : (narrow ? 0.6 : 0.62)) / Math.max(Math.abs(dy), 0.1), Math.min(z.w, z.h) / 21);
      var cx = z.x + z.w * (flat ? 0.5 : (narrow ? 0.36 : 0.4)), cy = z.y + z.h * (flat ? 0.6 : 0.5);
      A = [cx - dx * k / 2, cy - dy * k / 2]; B = [cx + dx * k / 2, cy + dy * k / 2];
      view = { k: k, kx: kx, ox: A[0] - a[0] * kx * k, oy: A[1] + a[1] * k };
    } else {
      A = [z.x + z.w * 0.17, z.y + z.h * 0.62]; B = [z.x + z.w * 0.83, z.y + z.h * 0.62];
    }
    var L = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1, u = [(B[0] - A[0]) / L, (B[1] - A[1]) / L], horiz = Math.abs(u[0]) >= Math.abs(u[1]);
    var n = [u[1], -u[0]]; if (horiz ? n[1] > 0 : n[0] < 0) n = [-n[0], -n[1]];
    // digital-money stations: ordered by where they appear in the routes
    var pos = {};
    o.routes.forEach(function (r) { r.steps.slice(0, -1).forEach(function (s, i) { var c = s.to_currency; if (c === o.from || c === o.to) return; (pos[c] = pos[c] || []).push((i + 1) / r.steps.length); }); });
    var mids = Object.keys(pos).map(function (c) { return { c: c, t: pos[c].reduce(function (x, y) { return x + y; }, 0) / pos[c].length, n: pos[c].length }; }).sort(function (x, y) { return x.t - y.t || y.n - x.n; });
    var st = {}, span = Math.max(L * 0.56, Math.min(horiz ? z.w * 0.6 : z.h * 0.6, (mids.length - 1) * 92)), crowd = mids.length > 1 && span / (mids.length - 1) < 80;
    var D = horiz ? Math.min(z.h * 0.38, 190) : Math.min(z.w * 0.4, 250), mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2;
    mids.forEach(function (m, i) {
      var t = mids.length > 1 ? (i / (mids.length - 1) - 0.5) * span : 0, d = D * (crowd && i % 2 ? 0.55 : 1);
      var p = [mx + u[0] * t + n[0] * d, my + u[1] * t + n[1] * d];
      p[0] = Math.max(z.x + 34, Math.min(z.x + z.w - 34, p[0])); p[1] = Math.max(z.y + 48, Math.min(z.y + z.h - 20, p[1]));
      st[m.c] = p;
    });
    // the edges of the map can squeeze two stations together: push them apart until both names can be read
    for (var pass = 0; pass < 12; pass++) mids.forEach(function (a, i) {
      mids.slice(i + 1).forEach(function (b) {
        var P = st[a.c], Q = st[b.c], ox = 82 - Math.abs(Q[0] - P[0]), oy = 42 - Math.abs(Q[1] - P[1]); if (ox <= 0 || oy <= 0) return;
        var ax = oy <= ox ? 1 : 0, push = (ax ? oy : ox) / 2 + 1, sg = Q[ax] >= P[ax] ? 1 : -1; P[ax] -= sg * push; Q[ax] += sg * push;
        [P, Q].forEach(function (p) { p[0] = Math.max(z.x + 34, Math.min(z.x + z.w - 34, p[0])); p[1] = Math.max(z.y + 48, Math.min(z.y + z.h - 20, p[1])); });
      });
    });
    st[o.from] = A; st[o.to] = B;
    return { W: W, H: H, z: z, A: A, B: B, st: st, mids: mids.map(function (m) { return m.c; }), view: view, n: n, u: u, L: L, horiz: horiz, narrow: narrow, geo: geo };
  }

  // each edge (from, to, venue, kind) is one line, shared by every route that uses it
  function edgesOf(o, g) {
    var by = {}, groups = {};
    o.routes.forEach(function (r) {
      r.steps.forEach(function (s) {
        var k = kindOf(s.via, r.kind), id = s.from_currency + '>' + s.to_currency + '>' + s.via + '>' + (k === 'app' ? 'app' : 'x');
        var e = by[id];
        if (!e) { e = by[id] = { id: id, a: s.from_currency, b: s.to_currency, via: s.via, kind: k, routes: [] }; var gk = e.a + '>' + e.b; (groups[gk] = groups[gk] || []).push(e); }
        e.routes.push(r); if (r.on) e.on = true;
      });
    });
    Object.keys(groups).forEach(function (gk) {
      var list = groups[gk], P = g.st[list[0].a], Q = g.st[list[0].b], direct = list[0].a === o.from && list[0].b === o.to;
      var room = direct ? (g.horiz ? g.z.h * 0.36 : g.z.w * 0.3) : g.narrow ? 26 : 46, gap = Math.min(direct ? 13 : 7, room / Math.max(list.length - 1, 1));
      var L = Math.hypot(Q[0] - P[0], Q[1] - P[1]) || 1, nn = [(Q[1] - P[1]) / L, -(Q[0] - P[0]) / L], sign = nn[0] * g.n[0] + nn[1] * g.n[1] > 0 ? -1 : 1;
      list.forEach(function (e, i) { e.pts = track(P, Q, direct ? sign * i * gap : (i - (list.length - 1) / 2) * gap); e.d = rounded(e.pts, 16); });
    });
    return Object.keys(by).map(function (id) { return by[id]; });
  }

  // ---- painting ----
  function land(svg, o, g) {
    var key = [o.from, o.to, g.W, g.H, Math.round(g.z.x), Math.round(g.z.y), Math.round(g.z.w), Math.round(g.z.h)].join();
    var host = svg.querySelector('.m-land');
    if (host && key === landKey) return; landKey = key;
    if (host) host.remove();
    host = el('g', { 'class': 'm-land' }); svg.insertBefore(host, svg.firstChild);
    if (!g.view) return;
    var v = g.view, base = '', hot = { a: '', b: '' }, ca = (DATA.cur[o.from] || {}).c || [], cb = (DATA.cur[o.to] || {}).c || [];
    Object.keys(DATA.land).forEach(function (cc) {
      var d = '';
      DATA.land[cc].forEach(function (r) {
        [-3600, 0, 3600].forEach(function (sh) {
          var x = sh, y = 0, s = '', x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
          for (var i = 0; i < r.length; i += 2) {
            x += r[i]; y += r[i + 1]; var X = v.ox + x / 10 * v.kx * v.k, Y = v.oy - y / 10 * v.k;
            if (X < x0) x0 = X; if (X > x1) x1 = X; if (Y < y0) y0 = Y; if (Y > y1) y1 = Y;
            s += (i ? 'L' : 'M') + f1(X) + ' ' + f1(Y);
          }
          if (x1 > 0 && x0 < g.W && y1 > 0 && y0 < g.H) d += s + 'Z';
        });
      });
      if (ca.indexOf(cc) > -1) hot.a += d; else if (cb.indexOf(cc) > -1) hot.b += d; else base += d;
    });
    el('path', { 'class': 'm-c', d: base }, host); el('path', { 'class': 'm-c a', d: hot.a }, host); el('path', { 'class': 'm-c b', d: hot.b }, host);
  }
  function pill(parent, x, y, text, cls, g, anchor) {
    var gr = el('g', { 'class': 'm-pill ' + cls }, parent), t = el('text', { 'text-anchor': 'middle', 'dominant-baseline': 'central' }, gr); t.textContent = text;
    var w = t.getComputedTextLength() + 22, h = 28;
    if (anchor === 'start') x += w / 2; else if (anchor === 'end') x -= w / 2;
    x = Math.max(g.z.x + w / 2 + 2, Math.min(g.z.x + g.z.w - w / 2 - 2, x)); y = Math.max(g.z.y + h / 2, Math.min(g.z.y + g.z.h - h / 2, y));
    gr.insertBefore(el('rect', { x: f1(x - w / 2), y: f1(y - h / 2), width: f1(w), height: h, rx: h / 2 }), t); t.setAttribute('x', f1(x)); t.setAttribute('y', f1(y));
    return gr;
  }
  function mid(pts) {
    var L = 0, i, s = []; for (i = 1; i < pts.length; i++) { s.push(Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])); L += s[s.length - 1]; }
    var h = L / 2; for (i = 0; i < s.length; i++) { if (h <= s[i]) { var t = h / (s[i] || 1); return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t]; } h -= s[i]; }
    return pts[0];
  }

  // a label moves off its line when it would cover a station
  function clear(m, w, g) {
    var free = function (x, y) { return Object.keys(g.st).every(function (c) { var p = g.st[c]; return Math.abs(p[0] - x) > w / 2 + 30 || Math.abs(p[1] - y) > 31; }); };
    var tries = [[0, 0], [0, -34], [0, 34], [0, -52], [0, 52], [w / 2 + 40, 0], [-w / 2 - 40, 0], [0, -74], [0, 74]];
    for (var i = 0; i < tries.length; i++) { var x = m[0] + tries[i][0], y = m[1] + tries[i][1]; if (x > g.z.x + w / 2 && x < g.z.x + g.z.w - w / 2 && y > g.z.y + 16 && y < g.z.y + g.z.h - 16 && free(x, y)) return [x, y]; }
    return m;
  }
  function draw(o) {
    last = o; cancelAnimationFrame(raf);
    var svg = o.svg, g = layout(o); if (g.W < 50 || g.z.h < 50) return null;
    svg.setAttribute('viewBox', '0 0 ' + g.W + ' ' + g.H); svg.setAttribute('width', g.W); svg.setAttribute('height', g.H);
    land(svg, o, g);
    var old = svg.querySelector('.m-net'); if (old) old.remove();
    var net = el('g', { 'class': 'm-net' + (o.routes.length > 26 ? ' many' : '') }, svg), edges = edgesOf(o, g);
    // the digital layer behind its stations
    if (g.mids.length) {
      var hull = g.mids.map(function (c) { return g.st[c]; }), h1 = hull.length > 1 ? hull : [[hull[0][0] - 1, hull[0][1]], hull[0]];
      el('path', { 'class': 'm-cloud', d: 'M' + h1.map(function (p) { return f1(p[0]) + ' ' + f1(p[1]); }).join('L') }, net);
      var top = hull.slice().sort(function (p, q) { return p[1] - q[1]; })[0], tx = el('text', { 'class': 'm-cloud-t', 'text-anchor': 'middle' }, net); tx.textContent = o.labels.cloud;
      var half = tx.getComputedTextLength() / 2, cxm = Math.max(g.z.x + half + 4, Math.min(g.z.x + g.z.w - half - 4, top[0]));
      tx.setAttribute('x', f1(cxm)); tx.setAttribute('y', f1(top[1] - 37));
    }
    if (!edges.length) el('path', { 'class': 'm-wait' + (o.live ? ' live' : ''), d: 'M' + f1(g.A[0]) + ' ' + f1(g.A[1]) + 'L' + f1(g.B[0]) + ' ' + f1(g.B[1]) }, net);
    edges.sort(function (a, b) { return (a.on ? 1 : 0) - (b.on ? 1 : 0); }).forEach(function (e) { e.node = el('path', { 'class': 'm-e ' + e.kind + (e.on ? ' on' : ''), d: e.d }, net); });
    // the chosen route on top
    var ch = o.chosen, hops = [];
    if (ch) {
      hops = ch.steps.map(function (s) { return edges.filter(function (e) { return e.a === s.from_currency && e.b === s.to_currency && e.via === s.via && e.routes.indexOf(ch) > -1; })[0]; }).filter(Boolean);
      var d = hops.map(function (e, i) { return i ? e.d.replace(/^M[^LQ]+/, '') : e.d; }).join('');
      el('path', { 'class': 'm-case', d: d }, net); var line = el('path', { 'class': 'm-way', d: d }, net);
      arrows(net, hops);
      if (o.animate && !reduce.matches && line.getTotalLength) travel(net, line);
    }
    var used = {}; if (ch) ch.steps.forEach(function (s) { used[s.from_currency] = used[s.to_currency] = 1; });
    g.mids.forEach(function (c) {
      var p = g.st[c], w = 20 + c.length * 9.5, s = el('g', { 'class': 'm-coin' + (used[c] ? ' used' : '') }, net);
      el('rect', { x: f1(p[0] - w / 2), y: f1(p[1] - 15), width: f1(w), height: 30, rx: 15 }, s);
      el('text', { x: f1(p[0]), y: f1(p[1]), 'text-anchor': 'middle', 'dominant-baseline': 'central' }, s).textContent = c;
    });
    [['A', g.A, o.labels.a, -1], ['B', g.B, o.labels.b, 1]].forEach(function (e) {
      var s = el('g', { 'class': 'm-end ' + e[0].toLowerCase() }, net);
      el('circle', { cx: f1(e[1][0]), cy: f1(e[1][1]), r: 16 }, s);
      el('text', { x: f1(e[1][0]), y: f1(e[1][1]), 'text-anchor': 'middle', 'dominant-baseline': 'central' }, s).textContent = e[0];
      var out = e[3];
      if (g.horiz) { var dir = g.u[0] * out; if (g.narrow) pill(net, e[1][0] + dir * 26, e[1][1] + 36, e[2], 'end', g); else pill(net, e[1][0] + dir * 24, e[1][1], e[2], 'end', g, dir > 0 ? 'start' : 'end'); }
      else pill(net, e[1][0], e[1][1] + (g.u[1] * out > 0 ? 36 : -36), e[2], 'end', g);
    });
    hops.forEach(function (e, i) {
      var nm = o.labels.venue(e.via), wide = hops.length === 1 || !g.narrow, m = clear(mid(e.pts), wide ? nm.length * 8.5 + 40 : 24, g);
      if (hops.length === 1 || !g.narrow) pill(net, m[0], m[1], (hops.length > 1 ? (i + 1) + '  ' : '') + nm, 'hop', g);
      else { var s = el('g', { 'class': 'm-pill hop' }, net); el('circle', { cx: f1(m[0]), cy: f1(m[1]), r: 12 }, s); el('text', { x: f1(m[0]), y: f1(m[1]), 'text-anchor': 'middle', 'dominant-baseline': 'central' }, s).textContent = i + 1; }
    });
    o.edges = edges; o.g = g;
    return { geo: g.geo };
  }
  // which way the money goes: small chevrons on the chosen line
  function arrows(net, hops) {
    hops.forEach(function (e) {
      var q = e.pts.length === 4 ? [e.pts[1], e.pts[2]] : e.pts, dx = q[1][0] - q[0][0], dy = q[1][1] - q[0][1], L = Math.hypot(dx, dy); if (L < 90) return;
      [0.22, 0.8].forEach(function (t) { el('path', { 'class': 'm-dir', d: 'M-2.5 -3L1.5 0L-2.5 3', transform: 'translate(' + f1(q[0][0] + dx * t) + ' ' + f1(q[0][1] + dy * t) + ') rotate(' + f1(Math.atan2(dy, dx) * 180 / Math.PI) + ')' }, net); });
    });
  }
  function travel(net, line) {
    var L = line.getTotalLength(), dot = el('circle', { 'class': 'm-dot', r: 7 }, net), t0 = 0, T = Math.min(1700, 700 + L * 1.4);
    line.style.strokeDasharray = L; line.style.strokeDashoffset = L;
    (function step(now) {
      if (!t0 && now) t0 = now; var t = t0 ? Math.min(1, (now - t0) / T) : 0, e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2, p = line.getPointAtLength(L * e);
      dot.setAttribute('cx', p.x); dot.setAttribute('cy', p.y); line.style.strokeDashoffset = L * (1 - e);
      if (t < 1) raf = requestAnimationFrame(step); else { dot.remove(); line.style.strokeDasharray = line.style.strokeDashoffset = ''; }
    })(0);
  }

  // ---- choosing on the map: the nearest line within a thumb's reach ----
  function nearest(ev) {
    if (!last || !last.edges || !last.edges.length) return null;
    var b = last.svg.getBoundingClientRect(), p = [ev.clientX - b.left, ev.clientY - b.top], best = null, bd = 24;
    last.edges.forEach(function (e) { for (var i = 1; i < e.pts.length; i++) { var d = segDist(p, e.pts[i - 1], e.pts[i]) - (e.on ? 2 : 0); if (d < bd) { bd = d; best = e; } } });
    return best;
  }
  function routeOn(e) {   // the route that arrives with most on this line; tapping again goes to the next one
    var rs = e.routes.slice().sort(function (a, b) { return (b.on ? 1 : 0) - (a.on ? 1 : 0) || b.they_receive - a.they_receive; });
    return rs[(rs.indexOf(last.chosen) + 1) % rs.length];
  }
  function wire(svg) {
    var hot = null;
    svg.addEventListener('click', function (ev) { var e = nearest(ev); if (e && last.onPick) last.onPick(routeOn(e)); });
    svg.addEventListener('pointermove', function (ev) {
      if (ev.pointerType === 'touch') return; var e = nearest(ev); if (e === hot) return;
      if (hot && hot.node) hot.node.classList.remove('hot'); hot = e; svg.style.cursor = e ? 'pointer' : ''; if (e && e.node) e.node.classList.add('hot');
    });
  }
  function redraw() { if (last) { last.animate = false; draw(last); } }
  window.CoinnectMap = { draw: draw, wire: wire, redraw: redraw, isCrypto: function (c) { return CRYPTO.test(c); }, knows: function (c) { return !!DATA.cur[c]; } };
})();
