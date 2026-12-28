/* Coinnect home: the calculator (you send / they receive) + ranked ways to send from GET /v1/quote. No frameworks, no third-party code.
   Default view: apps and banks first; crypto and P2P on their own tab, explained. Lab flag ?lab=ranking-all restores the old mixed list. */
(function () {
  var S = window.Site, t = S.t, esc = S.esc;
  var $ = function (s, r) { return (r || document).querySelector(s); };

  // code | country (en) | country (es) | extra search words
  var CUR = ('USD|United States|Estados Unidos|usa dollar;MXN|Mexico|México|peso;EUR|Euro area|Zona euro|europe;GBP|United Kingdom|Reino Unido|uk pound;CAD|Canada|Canadá|;BRL|Brazil|Brasil|real;ARS|Argentina|Argentina|peso;COP|Colombia|Colombia|;CLP|Chile|Chile|;PEN|Peru|Perú|sol;UYU|Uruguay|Uruguay|;BOB|Bolivia|Bolivia|;PYG|Paraguay|Paraguay|;VES|Venezuela|Venezuela|;DOP|Dominican Republic|República Dominicana|;GTQ|Guatemala|Guatemala|;HNL|Honduras|Honduras|;CRC|Costa Rica|Costa Rica|;NIO|Nicaragua|Nicaragua|;JMD|Jamaica|Jamaica|;HTG|Haiti|Haití|;NGN|Nigeria|Nigeria|naira;GHS|Ghana|Ghana|cedi;KES|Kenya|Kenia|;ZAR|South Africa|Sudáfrica|rand;UGX|Uganda|Uganda|;TZS|Tanzania|Tanzania|;EGP|Egypt|Egipto|;MAD|Morocco|Marruecos|;XOF|West Africa|África occidental|cfa senegal;INR|India|India|rupee;PHP|Philippines|Filipinas|;PKR|Pakistan|Pakistán|;BDT|Bangladesh|Bangladés|;LKR|Sri Lanka|Sri Lanka|;NPR|Nepal|Nepal|;IDR|Indonesia|Indonesia|;VND|Vietnam|Vietnam|;THB|Thailand|Tailandia|;MYR|Malaysia|Malasia|;SGD|Singapore|Singapur|;HKD|Hong Kong|Hong Kong|;CNY|China|China|yuan;JPY|Japan|Japón|yen;KRW|South Korea|Corea del Sur|;TWD|Taiwan|Taiwán|;AUD|Australia|Australia|;NZD|New Zealand|Nueva Zelanda|;CHF|Switzerland|Suiza|;SEK|Sweden|Suecia|;NOK|Norway|Noruega|;DKK|Denmark|Dinamarca|;PLN|Poland|Polonia|;CZK|Czechia|Chequia|;HUF|Hungary|Hungría|;RON|Romania|Rumania|;UAH|Ukraine|Ucrania|;TRY|Turkey|Turquía|lira;AED|United Arab Emirates|Emiratos Árabes|dubai;SAR|Saudi Arabia|Arabia Saudita|;ILS|Israel|Israel|;GEL|Georgia|Georgia|;KZT|Kazakhstan|Kazajistán|;USDT|Tether|Tether|stablecoin;USDC|USD Coin|USD Coin|stablecoin;BTC|Bitcoin|Bitcoin|;ETH|Ethereum|Ethereum|')
    .split(';').map(function (r) { var a = r.split('|'); return { code: a[0], en: a[1], es: a[2], extra: a[3] || '' }; });
  var BYCODE = {}; CUR.forEach(function (c) { BYCODE[c.code] = c; });
  var POP = [['USD', 'MXN', 500], ['MXN', 'USD', 10000], ['USD', 'BRL', 500], ['USD', 'NGN', 500], ['USD', 'INR', 500], ['USD', 'PHP', 500], ['USD', 'ARS', 500], ['EUR', 'USD', 500]];
  function country(code) { var c = BYCODE[code]; return c ? (S.lang === 'es' ? c.es : c.en) : code; }
  function label(f, to) { return country(f) + ' ' + t('to_word') + ' ' + country(to); }

  // Display names: the engine keeps source ids ("okexp2p (CriptoYa)"); people read the venue's own name.
  var NAMES = { okexp2p: 'OKX P2P', bybitp2p: 'Bybit P2P', binancep2p: 'Binance P2P', kucoinp2p: 'KuCoin P2P', huobip2p: 'HTX P2P', saldo: 'Saldo', vitawallet: 'Vita Wallet',
    ripio: 'Ripio', ripioexchange: 'Ripio Exchange', lemoncash: 'Lemon Cash', belo: 'Belo', buda: 'Buda', okx: 'OKX', kucoin: 'KuCoin', mexc: 'MEXC', bitso: 'Bitso' };
  function venue(via) {
    var s = String(via || '').replace(' (live)', '').replace(' (extra books)', '').replace(/\s*\((MX|PH|AR|CO|BR|CL|PE)\)$/, '');
    var m = s.match(/^(\S+) \(CriptoYa\)$/); if (m) return { name: NAMES[m[1].toLowerCase()] || m[1], src: 'CriptoYa' };
    m = s.match(/^(.+) DEX \((\w+)\)$/); if (m) return { name: m[1] + ' (' + m[2] + ' DEX)', src: '' };
    return { name: NAMES[s.toLowerCase()] || s, src: '' };
  }
  function isP2P(via) { return /p2p|CriptoYa|Yadio/i.test(via || ''); }
  function routeName(r) {
    var seen = [], out = [];
    r.steps.forEach(function (s) { var n = venue(s.via).name; if (seen.indexOf(n) < 0) { seen.push(n); out.push(n); } });
    return out.join(' + ');
  }
  function monogram(name) {
    var w = String(name).replace(/[^A-Za-z0-9 +]/g, '').split(/[ +]+/).filter(Boolean);
    return w.length > 1 ? (w[0][0] + w[1][0]).toUpperCase() : (w[0] || '?').slice(0, 2).replace(/^./, function (c) { return c.toUpperCase(); });
  }

  // last good answer per corridor, kept in this browser so a used-up quota shows it, not an empty page
  var CK = 'coinnect_last_';
  function saveLast(d) { try { localStorage.setItem(CK + d.from_currency + '_' + d.to_currency, JSON.stringify({ ts: Date.now(), data: d })); } catch (e) {} }
  function loadLast(f, to) { try { var v = JSON.parse(localStorage.getItem(CK + f + '_' + to) || 'null'); return v && v.data && v.data.routes && v.data.routes.length && Date.now() - v.ts < 864e5 ? v : null; /* nothing older than 24 h */ } catch (e) { return null; } }
  function clock(ms) { var d = new Date(ms); return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2); }
  function agoText(ms) { var m = Math.round((Date.now() - ms) / 60000); return m < 90 ? t('mk_ago_min', { m: Math.max(m, 1) }) : t('mk_ago_h', { h: Math.round(m / 60) }); }

  var q = new URLSearchParams(location.search);
  // Laboratorio vivo: the ranking default is a flag. apps-first (new default) | all-first (the mixed list as it was).
  var LAB = q.get('lab') === 'ranking-all' ? 'all-first' : 'apps-first';
  document.documentElement.setAttribute('data-lab-ranking', LAB);
  var st = { from: 'USD', to: 'MXN', amount: 500, filter: LAB === 'all-first' ? 'all' : 'transfer', userTab: false, all: false, data: null, seq: 0, mode: 'loading' };
  if (/^[A-Z0-9]{2,10}$/.test((q.get('from') || '').toUpperCase()) && /^[A-Z0-9]{2,10}$/.test((q.get('to') || '').toUpperCase())) {
    st.from = q.get('from').toUpperCase(); st.to = q.get('to').toUpperCase();
    var a = parseFloat(q.get('amount')); st.amount = a > 0 && isFinite(a) ? a : 500;
  }
  if (/^(transfer|crypto|all)$/.test(q.get('tab') || '')) { st.filter = q.get('tab'); st.userTab = true; }

  // ---- form ----
  function optHtml(sel) {
    var codes = CUR.map(function (c) { return c.code; });
    if (codes.indexOf(sel) < 0) codes.unshift(sel);
    return codes.map(function (c) { return '<option value="' + c + '"' + (c === sel ? ' selected' : '') + '>' + c + ' — ' + esc(country(c)) + '</option>'; }).join('');
  }
  // closed select shows only the code (it fits at 390 px); the open list shows code and country
  function shortLabels(s) { Array.prototype.forEach.call(s.options, function (o) { o.textContent = o.value; }); }
  function fillForm() {
    ['from', 'to'].forEach(function (id) {
      var s = $('#' + id); s.innerHTML = optHtml(st[id]); shortLabels(s);
      s.setAttribute('aria-label', t(id === 'from' ? 'from' : 'to') + ': ' + country(st[id]));
      if (!s._wired) {
        s._wired = true;
        s.addEventListener('focus', function () { var v = s.value; s.innerHTML = optHtml(v); });
        s.addEventListener('blur', function () { shortLabels(s); });
        s.addEventListener('change', function () { shortLabels(s); });
      }
    });
    if (document.activeElement !== $('#amount')) $('#amount').value = st.amount;
  }
  function chipsHtml() {
    return POP.map(function (p) {
      var on = p[0] === st.from && p[1] === st.to;
      return '<button class="chip corr" type="button" data-f="' + p[0] + '" data-t="' + p[1] + '" data-a="' + p[2] + '" aria-pressed="' + on + '" aria-label="' + esc(label(p[0], p[1])) + '">' + p[0] + ' → ' + p[1] + '</button>';
    }).join('');
  }
  function url() {
    var u = new URL(location.href), keep = u.searchParams.get('lang'), lab = u.searchParams.get('lab'); u.search = '';
    if (keep) u.searchParams.set('lang', keep); if (lab) u.searchParams.set('lab', lab);
    u.searchParams.set('from', st.from); u.searchParams.set('to', st.to); u.searchParams.set('amount', st.amount);
    if (st.userTab) u.searchParams.set('tab', st.filter);
    return u.pathname + u.search + location.hash;
  }

  // ---- numbers ----
  var skel = function () { return '<ul class="skel" aria-hidden="true"><li></li><li></li><li></li></ul>'; };
  function box(kind, title, body, extra) {
    return '<div class="state-box ' + kind + '" role="' + (kind === 'error' ? 'alert' : 'status') + '"><strong>' + esc(title) + '</strong>' + esc(body) + (extra || '') + '</div>';
  }
  function retryBtn() { return '<div class="chips"><button class="chip" type="button" id="retry">' + esc(t('retry')) + '</button></div>'; }
  // one number format for the whole answer: decimals follow the size of the amount, never "0" for a small crypto amount
  function adec(n) { n = Math.abs(n); return n >= 1000 ? 0 : n >= 1 ? 2 : 6; }
  function amt(n, dec) { return S.num(n, dec); }
  function pct(v) { var r = Math.round(v * 10) / 10; return (r > 0 ? '+' : r < 0 ? '−' : '') + S.num(Math.abs(r), 1) + '%'; }
  function signed(n, dec) { return (n > 0 ? '+' : n < 0 ? '−' : '') + amt(Math.abs(n), dec); }
  function usableRef(d) { return d.market_rate && !(d.market && (d.market.agreement === 'parallel' || d.market.agreement === 'conflict')); }
  function refRecv(d) { return usableRef(d) ? d.amount * d.market_rate : null; }
  function about(m) { return '~' + S.mins(m); }
  function limits(r) {
    var out = [];
    r.steps.forEach(function (s) { if (s.max_amount && s.max_amount < 1e6) out.push(t('lim_max', { n: amt(s.max_amount, adec(s.max_amount)), cur: s.from_currency, via: venue(s.via).name })); });
    return out;
  }

  // ---- one way to send ----
  var PILL = { live: 's_live', estimate: 's_estimate', survey: 's_survey', table: 's_table' };
  function vsCell(r, d, dec) {
    var vs = r.vs_market_pct, ref = refRecv(d);
    if (vs == null || ref == null) return '<span class="r-vs">' + esc(t('vs_none_short')) + '</span>';
    var diff = r.they_receive - ref, warn = vs > 0.15;
    return '<span class="r-vs' + (warn ? ' warn' : '') + '" title="' + esc(t(warn ? 'vs_ref_above' : 'vs_ref', { v: pct(vs) })) + '">' + signed(diff, dec) + ' · ' + pct(vs) + '</span>';
  }
  function railHtml(r) {
    var p2p = r.kind === 'crypto', h = '<ol class="rail' + (p2p ? ' p2p' : '') + '" aria-label="' + esc(t('steps_h')) + '">';
    r.steps.forEach(function (s, i) {
      var v = venue(s.via);
      if (!i) h += '<li class="st">' + esc(s.from_currency) + '</li>';
      h += '<li class="leg"><b>' + esc(v.name) + '</b>' + (v.src ? ' <span>' + esc(t('via_src', { src: v.src })) + '</span>' : '') +
        '<br><span class="fee">' + esc(t('fee_spread', { v: S.num(s.fee_pct, 2) })) + ' · ' + esc(about(s.estimated_minutes || 0)) + '</span></li>';
      h += '<li class="st">' + esc(s.to_currency) + '</li>';
    });
    return h + '</ol>';
  }
  function provHtml(r, d) {
    var srcs = r.steps.map(function (s) { return venue(s.via).src; }).filter(Boolean);
    var rows = [[t('p_kind'), t('n_' + (r.state || 'live'))]];
    if (srcs.length) rows.push([t('p_source'), srcs.filter(function (x, i) { return srcs.indexOf(x) === i; }).join(', ')]);
    else if (r.state === 'survey') rows.push([t('p_source'), t('p_rpw')]);
    rows.push([t('p_time'), about(r.total_time_minutes)]);
    limits(r).forEach(function (l) { rows.push([t('p_limit'), l]); });
    if (d.generated_at) rows.push([t('p_checked'), clock(Date.parse(d.generated_at))]);
    return '<div><h4>' + esc(t('prov_h')) + '</h4><dl class="prov">' + rows.map(function (x) { return '<div><dt>' + esc(x[0]) + '</dt><dd>' + esc(x[1]) + '</dd></div>'; }).join('') + '</dl></div>';
  }
  function aboveHtml(r, d) {
    if (!(r.vs_market_pct > 0.15) || refRecv(d) == null) return '';
    var last = venue(r.steps[r.steps.length - 1].via).name, p2p = r.kind === 'crypto';
    var names = routeName(r), lim = limits(r);
    var items = [t('ab_accounts', { names: names })];
    if (lim.length) items.push(t('ab_limit', { lim: lim.join('; ') }));
    items.push(t('ab_move')); items.push(t('ab_notc'));
    return '<div class="above-box full"><p><strong>' + esc(t('ab_h', { v: pct(r.vs_market_pct) })) + '</strong> ' +
      esc(p2p ? t(isP2P(r.steps[r.steps.length - 1].via) && /p2p/i.test(r.steps[r.steps.length - 1].via) ? 'ab_p2p' : 'ab_local', { venue: last }) : t('ab_thin')) + '</p><ul>' + items.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul></div>';
  }
  function routeHtml(r, i, dec, d) {
    var to = d.to_currency, name = routeName(r), k = r.kind === 'crypto' ? 'k-crypto' : 'k-transfer';
    var path = r.kind === 'crypto' ? r.steps.map(function (s, j) { return (j ? '' : s.from_currency + ' → ') + s.to_currency; }).join(' → ') : '';
    var note = t('n_' + (r.state || 'live'));
    return '<li class="route ' + k + (i ? '' : ' best') + '"><details><summary>' +
      '<span class="mt" aria-hidden="true">' + esc(monogram(name)) + '</span>' +
      '<span class="r-path">' + esc(name) + (i ? '' : '<span class="flag">' + esc(t('best_flag')) + '</span>') + '</span>' +
      '<span class="r-recv"><strong>' + amt(r.they_receive, dec) + '</strong>' + (i ? '' : ' <span class="r-cur">' + esc(to) + '</span>') + '</span>' +
      '<span class="r-meta">' + (path ? '<span class="via">' + esc(path) + '</span>' : '') + '<span class="r-time">' + esc(about(r.total_time_minutes)) + '</span>' +
      '<span class="pill ' + (r.state || 'live') + '" title="' + esc(note) + '">' + esc(t(PILL[r.state] || 's_live')) + '</span></span>' +
      vsCell(r, d, dec) + '</summary>' +
      '<div class="r-body"><div><h4>' + esc(t('steps_h')) + '</h4>' + railHtml(r) + (r.steps.some(function (s) { return / DEX \(/.test(s.via); }) ? '<p class="why">' + esc(t('dex_note')) + '</p>' : '') + '</div>' +
      provHtml(r, d) + aboveHtml(r, d) + '<p class="confirm full">' + esc(t('confirm')) + '</p></div></details></li>';
  }
  function pick(routes) {
    var by = function (a, b) { return b.they_receive - a.they_receive; };
    var cr = routes.filter(function (r) { return r.kind === 'crypto'; }).sort(by), tr = routes.filter(function (r) { return r.kind !== 'crypto'; }).sort(by);
    return { cr: cr, tr: tr, all: routes.slice().sort(by) };
  }
  function listFor(p) { return st.filter === 'crypto' ? p.cr : st.filter === 'all' ? p.all : p.tr; }

  // ---- the strip: every way to send on one line, the reference as a dashed mark ----
  function stripHtml(d, p, dec) {
    var ref = refRecv(d), vals = p.all.map(function (r) { return r.they_receive; });
    if (ref != null) vals.push(ref);
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), span = hi - lo || 1;
    var x = function (v) { return (100 * (v - lo) / span).toFixed(2); };
    var cur = listFor(p), top = cur[0];
    var dots = p.all.slice().reverse().map(function (r) {
      var on = cur.indexOf(r) > -1;
      return '<i class="' + (on ? 'on' : '') + (r.kind === 'crypto' ? ' p2p' : '') + (r === top ? ' top' : '') + '" style="left:' + x(r.they_receive) + '%"></i>';
    }).join('');
    var mark = ref != null ? '<b style="left:' + x(ref) + '%"></b>' : '';
    var summary = t('strip_sr', { n: p.all.length, lo: amt(lo, dec), hi: amt(hi, dec), to: d.to_currency, ref: ref != null ? amt(ref, dec) : '-' });
    return '<figure class="strip" aria-label="' + esc(summary) + '"><figcaption class="strip-h"><span>' + esc(t('strip_h', { n: p.all.length })) + '</span><span>' +
      esc(ref != null ? t('strip_ref', { ref: amt(ref, dec), to: d.to_currency }) : t('vs_none')) + '</span></figcaption>' +
      '<div class="strip-track" aria-hidden="true">' + mark + dots + '</div><div class="strip-ax" aria-hidden="true"><span>' + amt(lo, dec) + '</span><span>' + amt(hi, dec) + ' ' + esc(d.to_currency) + '</span></div></figure>';
  }

  // ---- reference: apart from the ways to send ----
  function ago(s) { if (s == null || s < 90) return t('mk_ago_now'); return s < 5400 ? t('mk_ago_min', { m: Math.round(s / 60) }) : t('mk_ago_h', { h: Math.round(s / 3600) }); }
  function rdec(r) { return r >= 100 ? 2 : r < 1 ? 5 : 4; }
  function refName(n) { return String(n).replace(/\s*\([A-Z]{2}\)$/, ''); }
  function referenceHtml(d) {
    var inner = officialHtml(d) + marketHtml(d); if (!inner) return '';
    var o = d.market && d.market.official;
    var os = o && (d.market.sources || []).filter(function (x) { return x.official && x.name === o.name; })[0];
    var src = os && os.age_seconds != null ? '<p class="ref-src">' + esc(t('ref_src', { name: refName(o.name), when: ago(os.age_seconds) })) + '</p>' : '';
    return '<section class="ref" aria-labelledby="ref-h"><h3 id="ref-h">' + esc(t('ref_h')) + '</h3><p class="ref-what">' + esc(t('ref_what')) + '</p>' + inner + src + '</section>';
  }
  function officialHtml(d) {
    var o = d.market && d.market.official; if (!o) return '';
    return '<p class="official"><strong>' + esc(t('mk_official_line', { name: refName(o.name), rate: S.num(o.rate, rdec(o.rate)), from: d.from_currency, to: d.to_currency })) + '</strong></p>';
  }
  function marketHtml(d) {
    var m = d.market; if (!m) return '';
    var k = m.agreement === 'parallel' ? 'mk_parallel' : m.agreement === 'conflict' ? 'mk_conflict' : m.n === 1 ? 'mk_one' : m.agreement === 'differ' ? 'mk_differ' : 'mk_agree';
    var title = t(k, { rate: S.num(m.median, rdec(m.median)), to: esc(d.to_currency), from: esc(d.from_currency), n: m.n, sp: m.spread_pct });
    var rows = m.sources.map(function (s) {
      return '<li><span>' + (s.official ? esc(t('mk_official_src', { name: refName(s.name) })) : esc(s.name)) + '</span><span><strong>' + S.num(s.rate, rdec(s.rate)) + '</strong> <span class="a">' + esc(ago(s.age_seconds)) + '</span></span></li>';
    }).join('');
    var warn = m.agreement === 'conflict' || m.agreement === 'parallel';
    return '<details class="mkt' + (warn ? ' warn' : '') + '"><summary>' + title + '</summary><ul>' + rows + '</ul><p>' + esc(t('mk_rule')) + '</p></details>';
  }
  function lead(d, p) {
    var f = d.from_currency, to = d.to_currency, best = p.all[0], tr = p.tr[0], cr = p.cr[0];
    var dec = adec(best.they_receive), h = t('lead_send', { amt: S.num(d.amount, d.amount % 1 ? 2 : 0), from: esc(f) });
    if (refRecv(d) != null) h += t('lead_mid', { mid: amt(refRecv(d), dec), to: esc(to) });
    if (tr) h += t('lead_tr2', { tr: amt(tr.they_receive, dec), to: esc(to), name: esc(routeName(tr)) });
    if (cr) h += t('lead_cr', { cr: amt(cr.they_receive, dec), to: esc(to) });
    if (refRecv(d) == null) h += t('lead_nm');
    return h;
  }

  // ---- the calculator's answer: best way in the tab you look at ----
  function answer(d, p) {
    var out = $('#recv'), bestEl = $('#cxbest'), box = $('#cxrecv');
    box.classList.toggle('p2p', st.filter === 'crypto');
    if (!d || st.mode !== 'ok') {
      out.classList.add('wait'); out.textContent = st.mode === 'loading' ? '…' : '—';
      bestEl.textContent = st.mode === 'loading' ? t('loading') : ''; return;
    }
    var list = listFor(p), r = list[0] || p.all[0], dec = adec(p.all[0].they_receive), ref = refRecv(d);
    out.classList.remove('wait'); out.textContent = amt(r.they_receive, dec);
    var h = t('cx_with', { name: '<strong>' + esc(routeName(r)) + '</strong>' }) + ' · ' + esc(about(r.total_time_minutes));
    if (ref != null && r.vs_market_pct != null) {
      var diff = r.they_receive - ref;
      if (r.vs_market_pct > 0.15) h += ' · <span class="above">' + esc(t('cx_above', { n: amt(diff, dec), to: d.to_currency, v: pct(r.vs_market_pct) })) + '</span>';
      else if (r.vs_market_pct < -0.05) h += ' · <span class="vsd">' + esc(t('cx_below', { n: amt(-diff, dec), to: d.to_currency, v: pct(r.vs_market_pct) })) + '</span>';
      else h += ' · <span class="vsd">' + esc(t('cx_at')) + '</span>';
    }
    bestEl.innerHTML = h;
  }

  function tabsHtml(p) {
    var tabs = [['transfer', 'f_transfer', p.tr.length], ['crypto', 'f_crypto', p.cr.length]];
    if (LAB === 'all-first') tabs.push(['all', 'f_all', p.all.length]);
    return '<div class="tabs' + (tabs.length > 2 ? ' three' : '') + '" role="tablist" aria-label="' + esc(t('filter_label')) + '">' + tabs.map(function (f) {
      return '<button class="tab t-' + f[0] + '" role="tab" type="button" data-fl="' + f[0] + '" aria-selected="' + (st.filter === f[0]) + '"' + (f[2] ? '' : ' disabled') + '>' + esc(t(f[1])) + ' <span class="n">' + f[2] + '</span></button>';
    }).join('') + '</div>';
  }
  function explainHtml() {
    var open = st.explainOpen != null ? st.explainOpen : !!(window.matchMedia && matchMedia('(min-width: 1000px)').matches);   // open on wide screens, one tap away on phones
    return '<details class="explain" id="explain"' + (open ? ' open' : '') + '><summary>' + esc(t('cr_h')) + '</summary><p>' + esc(t('cr_what')) + '</p><ul><li>' + esc(t('cr_1')) + '</li><li>' + esc(t('cr_2')) + '</li><li>' + esc(t('cr_3')) + '</li></ul><p>' + esc(t('cr_who')) + '</p></details>';
  }
  function teaserHtml(d, p, dec) {
    var cr = p.cr[0], tr = p.tr[0]; if (!cr || !tr || cr.they_receive <= tr.they_receive) return '';
    return '<div class="teaser"><span>' + esc(t('teaser', { n: amt(cr.they_receive, dec), to: d.to_currency, v: cr.vs_market_pct != null ? pct(cr.vs_market_pct) : '' })) + '</span><button type="button" data-fl="crypto">' + esc(t('teaser_btn')) + '</button></div>';
  }

  // ---- rendering ----
  function render() {
    var el = $('#results'), h, head = '<h2 class="corr-h">' + esc(label(st.from, st.to)) + ' <span class="codes">' + esc(st.from + ' → ' + st.to) + '</span></h2>';
    if (st.mode === 'loading') {
      h = head + '<p class="sr" role="status">' + esc(t('loading_sr')) + '</p>' + skel();
    } else if (st.mode === 'empty') {
      var alt = POP.map(function (p) { return '<button class="chip corr" type="button" data-f="' + p[0] + '" data-t="' + p[1] + '" data-a="' + p[2] + '">' + p[0] + ' → ' + p[1] + '</button>'; }).join('');
      h = box('', t('empty_title', { from: st.from, to: st.to }), t('empty_body'), '<div class="chips">' + alt + '</div>');
    } else if (st.mode === 'noexec') {
      h = head + box('', t('noexec_title', { from: st.from, to: st.to }), t('noexec_body')) + referenceHtml(st.data);
    } else if (st.mode === 'amount') {
      h = box('error', t('bad_amount'), '');
    } else if (st.mode.indexOf('err') === 0) {
      var k = st.mode;
      h = box('error', t(k === 'err' ? 'err_title' : k), t(k === 'err' ? 'err_body' : k + '_body', { time: st.backAt ? clock(st.backAt) : '' }), retryBtn());
    } else {
      var d = st.data, p = pick(d.routes);
      if (!st.userTab && st.filter === 'transfer' && !p.tr.length) st.filter = 'crypto';   // a corridor with no app or bank: show what exists, explained
      var full = listFor(p), list = st.all ? full : full.slice(0, 6), dec = adec(p.all[0].they_receive);
      var cachedBox = '';
      if (st.cached) {
        var c = st.cached;
        cachedBox = '<div class="state-box" role="status"><strong>' + esc(t('cached_note', { time: clock(c.ts), age: agoText(c.ts), back: clock(c.back) })) + '</strong>' +
          (Number(d.amount) !== Number(st.amount) ? esc(t('cached_other', { amt: S.num(st.amount), camt: S.num(d.amount), from: d.from_currency, time: clock(c.ts) })) : '') + '</div>';
      }
      h = cachedBox + head + tabsHtml(p) + (st.filter === 'crypto' ? explainHtml() : '') + stripHtml(d, p, dec) +
        '<section class="ways" aria-labelledby="ways-h"><h3 id="ways-h">' + esc(t(st.filter === 'crypto' ? 'ways_cr' : st.filter === 'all' ? 'ways_h' : 'ways_tr')) + '</h3><ol class="routes">' +
        list.map(function (r, i) { return routeHtml(r, i, dec, d); }).join('') + '</ol></section>';
      if (full.length > 6) h += '<p class="showall"><button class="chip" type="button" id="showall">' + esc(st.all ? t('show_less') : t('show_all', { n: full.length })) + '</button></p>';
      if (st.filter === 'transfer') h += teaserHtml(d, p, dec);
      h += '<p class="lead">' + lead(d, p) + '</p>' + referenceHtml(d);
    }
    el.innerHTML = h;
    $('#chips').innerHTML = chipsHtml();
    answer(st.data, st.mode === 'ok' ? pick(st.data.routes) : null);
  }

  // ---- data ----
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function edgeDelay(res) {
    if (res.status !== 429 || (res.headers.get('content-type') || '').indexOf('json') > -1) return 0;
    return Math.min(Number(res.headers.get('retry-after')) || 10, 30) * 1000 + 250;
  }
  async function load() {
    var seq = ++st.seq;
    if (!(st.amount > 0)) { st.mode = 'amount'; render(); return; }
    st.mode = 'loading'; render();
    history.replaceState(null, '', url());
    if (!navigator.onLine) { st.mode = 'err_offline'; render(); return; }
    var mode = null, data = null;
    for (var i = 0; i < 3; i++) {
      try {
        var ctl = new AbortController(), tid = setTimeout(function () { ctl.abort(); }, 20000);
        var res = await fetch('/v1/quote?from=' + encodeURIComponent(st.from) + '&to=' + encodeURIComponent(st.to) + '&amount=' + encodeURIComponent(st.amount), { signal: ctl.signal });
        clearTimeout(tid);
        var dl = edgeDelay(res);
        if (dl && i < 2) { await sleep(dl); continue; }
        if (seq !== st.seq) return;
        if (res.status === 404) { mode = 'empty'; break; }
        if (res.status === 429) {
          var why = res.headers.get('x-ratelimit-reason') || '', wait = Number(res.headers.get('retry-after')) || 60;
          st.backAt = Date.now() + wait * 1000;
          mode = why === 'daily_limit' ? 'err_429d' : why === 'hourly_limit' ? 'err_429h' : 'err_429';
          break;
        }
        if (res.status === 503 && i < 2) { await sleep(2000 * (i + 1)); continue; }
        if (res.status === 503) { mode = 'err_503'; break; }
        if (!res.ok) { mode = 'err'; break; }
        data = await res.json();
        if (!data.routes || !data.routes.length) mode = 'noexec'; else { mode = 'ok'; saveLast(data); }
        break;
      } catch (e) {
        if (seq !== st.seq) return;
        mode = navigator.onLine ? 'err' : 'err_offline';
        if (i < 2 && navigator.onLine) { await sleep(1500); continue; }
        break;
      }
    }
    if (seq !== st.seq) return;
    st.mode = mode || 'err'; st.data = data; st.all = false; st.cached = null;
    if (st.mode.indexOf('err_429') === 0) {            // quota used up: show the last good answer for this corridor
      var last = loadLast(st.from, st.to);
      if (last) { st.data = last.data; st.cached = { ts: last.ts, back: st.backAt }; st.mode = 'ok'; }
    }
    render();
  }

  // ---- events ----
  function set(f, to, a) { st.from = f; st.to = to; if (a) st.amount = Number(a); if (!st.userTab && LAB !== 'all-first') st.filter = 'transfer'; fillForm(); load(); }
  document.addEventListener('click', function (e) {
    var c = e.target.closest('.chip[data-f]');
    if (c) { set(c.dataset.f, c.dataset.t, c.dataset.a); return; }
    var fl = e.target.closest('[data-fl]');
    if (fl) {
      st.filter = fl.dataset.fl; st.userTab = true; st.all = false; history.replaceState(null, '', url()); render();
      if (fl.closest('.teaser')) { var tb = document.querySelector('.tab[data-fl="crypto"]'); if (tb) { tb.focus(); tb.scrollIntoView({ block: 'nearest' }); } }
      return;
    }
    if (e.target.closest('#showall')) { st.all = !st.all; render(); return; }
    if (e.target.closest('#retry')) { load(); return; }
  });
  document.addEventListener('toggle', function (e) { if (e.target.id === 'explain') st.explainOpen = e.target.open; }, true);
  document.addEventListener('keydown', function (e) {   // arrow keys move between the two tabs
    var tb = e.target.closest && e.target.closest('.tab'); if (!tb || (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft')) return;
    var all = Array.prototype.slice.call(document.querySelectorAll('.tab:not([disabled])')), i = all.indexOf(tb);
    var nx = all[(i + (e.key === 'ArrowRight' ? 1 : all.length - 1)) % all.length]; if (nx) { nx.click(); var n2 = document.querySelector('.tab[data-fl="' + nx.dataset.fl + '"]'); if (n2) n2.focus(); }
  });
  $('#from').addEventListener('change', function () { set(this.value, st.to); });
  $('#to').addEventListener('change', function () { set(st.from, this.value); });
  $('#swap').addEventListener('click', function () { set(st.to, st.from); });
  var tm; $('#amount').addEventListener('input', function () { clearTimeout(tm); var v = this.value; tm = setTimeout(function () { st.amount = parseFloat(v); load(); }, 500); });
  $('#qform').addEventListener('submit', function (e) { e.preventDefault(); });

  // search over currencies and countries
  var qi = $('#q'), sug = $('#sug'), sel = -1, shown = [];
  function suggestions(v) {
    v = v.trim().toLowerCase(); if (!v) return [];
    var out = [];
    CUR.forEach(function (c) {
      if ((c.code + ' ' + c.en + ' ' + c.es + ' ' + c.extra).toLowerCase().indexOf(v) < 0) return;
      var base = st.from === c.code ? 'USD' : st.from;
      if (base !== c.code) { out.push({ f: base, to: c.code }); out.push({ f: c.code, to: base }); }
    });
    return out.slice(0, 8);
  }
  function renderSug(list) {
    shown = list; sel = -1;
    sug.innerHTML = list.map(function (it, i) { return '<li role="option" data-i="' + i + '"><b>' + esc(it.f + ' → ' + it.to) + '</b><span>' + esc(label(it.f, it.to)) + '</span></li>'; }).join('');
    sug.hidden = !list.length; qi.setAttribute('aria-expanded', list.length ? 'true' : 'false');
  }
  function choose(i) { if (!shown[i]) return; set(shown[i].f, shown[i].to); qi.value = ''; renderSug([]); }
  qi.addEventListener('input', function () { renderSug(suggestions(qi.value)); });
  qi.addEventListener('keydown', function (e) {
    var o = sug.querySelectorAll('li');
    if (e.key === 'ArrowDown' && o.length) sel = (sel + 1) % o.length; else if (e.key === 'ArrowUp' && o.length) sel = (sel - 1 + o.length) % o.length;
    else if (e.key === 'Enter') { choose(sel < 0 ? 0 : sel); return; } else if (e.key === 'Escape') { renderSug([]); return; } else return;
    e.preventDefault(); Array.prototype.forEach.call(o, function (x, i) { x.setAttribute('aria-selected', i === sel ? 'true' : 'false'); });
  });
  sug.addEventListener('click', function (e) { var li = e.target.closest('li'); if (li) choose(+li.dataset.i); });
  document.addEventListener('keydown', function (e) { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); qi.focus(); } });

  // ---- sources summary, API key, copy ----
  function loadSources() {
    var box = $('#srcbox');
    window.CoinnectSources.load().then(function (d) {
      var s = d.summary || {}, live = (s.live_fresh || 0), tot = live + (s.live_stale || 0);
      $('#f-live').textContent = t('of', { a: live, b: tot });
      $('#f-est').textContent = t('providers', { n: s.estimates || 0 });
      $('#f-last').textContent = window.CoinnectSources.stamp(s.last_refresh);
      $('#f-int').textContent = Math.round((s.refresh_interval_seconds || 300) / 60) === 5 ? t('f_int_v') : String(Math.round((s.refresh_interval_seconds || 300) / 60)) + ' min';
      box.innerHTML = window.CoinnectSources.notAnswering(d) + window.CoinnectSources.summaryHtml(d) + '<p class="more"><a href="/sources">' + esc(t('src_all')) + '</a></p>';
    }).catch(function () { box.innerHTML = '<p class="stamp">' + esc(t('src_err')) + '</p>'; });
  }
  $('#keybtn').addEventListener('click', async function () {
    var out = $('#keyout'); out.hidden = true; this.disabled = true;
    try {
      var r = await fetch('/v1/keys', { method: 'POST' }); var j = await r.json();
      if (!j.api_key) throw new Error('no key');
      out.innerHTML = '<code id="keyval">' + esc(j.api_key) + '</code><button class="chip" type="button" id="keycopy">' + esc(t('key_copy')) + '</button><span class="stamp">' + esc(t('key_note')) + '</span>';
    } catch (e) { out.innerHTML = '<span class="stamp">' + esc(t('key_err')) + '</span>'; }
    out.hidden = false; this.disabled = false;
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest('#keycopy,[data-copy]'); if (!b) return;
    var txt = b.id === 'keycopy' ? $('#keyval').textContent : b.getAttribute('data-copy'), old = b.textContent;
    (navigator.clipboard ? navigator.clipboard.writeText(txt) : Promise.reject()).then(function () { b.textContent = t('copied'); setTimeout(function () { b.textContent = old; }, 1500); }, function () {});
  });

  // nav highlight
  var links = Array.prototype.slice.call(document.querySelectorAll('nav.bottom-nav a[href^="#"]'));
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) { es.forEach(function (en) { if (en.isIntersecting) links.forEach(function (a) { a.setAttribute('aria-current', a.getAttribute('href') === '#' + en.target.id ? 'true' : 'false'); }); }); }, { rootMargin: '-40% 0px -55% 0px' });
    ['compare', 'method', 'sources', 'api'].forEach(function (id) { var el = document.getElementById(id); if (el) io.observe(el); });
  }

  // installable and readable offline (sw.js: network first for pages and /v1, cache first for versioned /static)
  if ('serviceWorker' in navigator && location.protocol === 'https:' && !window.COINNECT_PREVIEW) {
    window.addEventListener('load', function () { navigator.serviceWorker.register('/sw.js').catch(function () {}); });
  }

  S.onLang.push(function () { fillForm(); render(); loadSources(); });
  document.addEventListener('DOMContentLoaded', function () { fillForm(); $('#chips').innerHTML = chipsHtml(); load(); loadSources(); });
})();
