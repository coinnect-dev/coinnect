/* Source list shared by the home page and /sources. Reads GET /v1/providers/status. */
(function () {
  var S = window.Site, t = S.t, esc = S.esc;
  var ORDER = [
    ['exchange', 'g_ex', 'exchanges'], ['p2p', 'g_p2p', 'p2p'], ['central_bank', 'g_cb', 'central-banks'],
    ['wise', 'g_wise', 'wise'], ['estimate', 'g_est', 'estimates']
  ];
  function isAR(p) { return /\(AR\)$/.test(p.name); }
  function state(p) {
    if (p.kind === 'estimate') return ['est', t('p_est'), t('d_est')];
    if (p.kind === 'fee_table') return ['est', t('p_fee'), t('d_fee')];
    if (p.stale || p.data_stale) return ['stale', t('p_stale'), t('d_stale')];
    var age = p.age_seconds;
    return ['live', t('p_live'), (age == null || age < 600) ? t('d_live', { n: S.num(p.edges) }) : t('d_daily', { n: S.num(p.edges), m: Math.round(age / 60) })];
  }
  function groups(providers) {
    return ORDER.map(function (g) {
      var items = providers.filter(function (p) { return (p.group || 'exchange') === g[0]; });
      return { key: g[0], title: t(g[1]), id: g[2], items: items };
    }).filter(function (g) { return g.items.length; });
  }
  function count(g) { var ar = g.items.filter(isAR).length; return g.items.length - ar + (ar ? 1 : 0); }
  function li(p) { var s = state(p); return '<li><span class="sn">' + esc(p.name) + '</span><span class="pill ' + s[0] + '">' + s[1] + '</span><span class="sd">' + esc(s[2]) + '</span></li>'; }
  function groupHtml(g, open) {
    var ar = g.items.filter(isAR), rest = g.items.filter(function (p) { return !isAR(p); });
    var rows = rest.map(li).join('');
    if (ar.length) rows += '<li><span class="sn">' + esc(t('ar_group', { n: ar.length })) + '</span><span class="pill live">' + t('p_live') + '</span><span class="sd">' + esc(t('d_ar')) + '</span></li>';
    var n = count(g);
    return '<details class="sgroup"' + (open ? ' open' : '') + ' id="' + g.id + '"><summary><span>' + esc(g.title) + '</span><span class="muted">' + (n === 1 ? t('source_1') : t('sources_n', { n: n })) + '</span></summary><ul class="slist">' + rows + '</ul></details>';
  }
  function summaryHtml(data) {
    var gs = groups(data.providers);
    return '<ul class="sumlist">' + gs.map(function (g) {
      return '<li><a href="/sources#' + g.id + '"><span>' + esc(g.title) + '</span><span class="muted">' + count(g) + ' · ' + (g.key === 'estimate' ? t('p_est') : t('p_live')) + '</span></a></li>';
    }).join('') + '</ul>';
  }
  function notAnswering(data) {
    var na = (data.summary && data.summary.not_answering) || [];
    if (!na.length) return '';
    var names = na.map(function (x) { return x.name + ' (' + x.why + ')'; }).join('; ');
    return '<details class="notice"><summary><strong>' + esc(t('notanswer_h')) + '</strong> <span class="mono">' + na.length + '</span></summary><p>' + esc(t('notanswer_b', { names: names })) + '</p></details>';
  }
  function stamp(iso) { return iso ? iso.slice(0, 10) + ' ' + iso.slice(11, 16) + ' UTC' : '-'; }
  function load() {
    return fetch('/v1/providers/status', { headers: { Accept: 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error('status ' + r.status); return r.json();
    });
  }
  window.CoinnectSources = { load: load, groups: groups, groupHtml: groupHtml, summaryHtml: summaryHtml, notAnswering: notAnswering, stamp: stamp };
})();
