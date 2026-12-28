// Shared header chrome for the long-form pages (/about, /whitepaper): language picker,
// translated navigation and the "this page is English" note. Needs /static/i18n.js first.
// The body text of these pages is English only on purpose; only the chrome is translated.
(function () {
  var css = [
    '.cn-bar{position:sticky;top:0;z-index:100;display:flex;align-items:center;justify-content:space-between;gap:.75rem;flex-wrap:wrap;padding:.6rem 1.25rem;font-family:"Schibsted Grotesk",system-ui,sans-serif;font-size:.85rem;background:var(--cn-bg);border-bottom:1px solid var(--cn-line);color:var(--cn-fg)}',
    '.cn-bar a{color:var(--cn-fg);text-decoration:none}',
    '.cn-logo{display:inline-flex;align-items:center;gap:.5rem;font-weight:700}',
    '.cn-nav{display:flex;align-items:center;gap:.25rem;flex-wrap:wrap}',
    '.cn-nav a,.cn-nav button{padding:.4rem .6rem;border-radius:22px;color:var(--cn-muted);background:none;border:0;font:inherit;cursor:pointer;min-height:44px;display:inline-flex;align-items:center}',
    '.cn-nav a:hover,.cn-nav button:hover{color:var(--cn-accent)}',
    '.cn-nav a[aria-current="page"]{color:var(--cn-fg);font-weight:600}',
    '#langPicker{position:relative}',
    '#langDropdown{position:absolute;right:0;top:100%;z-index:150;min-width:170px;max-height:70vh;overflow:auto;padding:.25rem 0;background:var(--cn-bg);border:1px solid var(--cn-line);border-radius:20px;box-shadow:0 10px 30px rgba(0,0,0,.25)}',
    '#langDropdown.hidden{display:none}',
    '#langDropdown button{display:flex;width:100%;gap:.5rem;text-align:start;padding:.55rem .85rem;min-height:44px;color:var(--cn-fg)}',
    '#langBtn .hidden{display:none}',
    '@media(min-width:640px){#langBtn .sm\\:inline{display:inline}}',
    '.cn-en-note{display:none;max-width:780px;margin:1rem auto 0;padding:.6rem .9rem;border-radius:22px;font:.85rem/1.5 "Schibsted Grotesk",system-ui,sans-serif;background:var(--cn-note-bg);color:var(--cn-fg);border:1px solid var(--cn-line)}',
    '.cn-en-note.on{display:block}',
    '.cn-cta{display:flex;flex-wrap:wrap;gap:.6rem;margin:1.25rem 0 2rem;font-family:"Schibsted Grotesk",system-ui,sans-serif}',
    '.cn-cta a{display:inline-flex;align-items:center;min-height:44px;padding:.55rem 1rem;border-radius:24px;font-size:.9rem;font-weight:600;text-decoration:none;border:1px solid var(--cn-accent);color:var(--cn-accent)}',
    '.cn-cta a.primary{background:var(--cn-accent);color:var(--cn-on-accent,#fff)}',
    '.cn-cta a:hover{opacity:.85;text-decoration:none}'
  ].join('\n');
  var st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  function build() {
    var host = document.getElementById('langPicker');
    if (host && typeof LANGS !== 'undefined') {
      var h = '<button id="langBtn" type="button" aria-haspopup="true" aria-label="Language">🌐 <span class="hidden sm:inline">Language</span> ▾</button>' +
        '<div id="langDropdown" class="hidden" role="menu">';
      Object.keys(LANGS).forEach(function (c) {
        h += '<button type="button" role="menuitem" data-lang="' + c + '">' + LANGS[c].flag + ' ' + LANGS[c].name + '</button>';
      });
      host.innerHTML = h + '</div>';
      host.addEventListener('click', function (e) {
        var b = e.target.closest('button');
        if (!b) return;
        if (b.id === 'langBtn') { toggleLangDropdown(); return; }
        if (b.dataset.lang) setLang(b.dataset.lang);
      });
    }
    var note = document.getElementById('enNote');
    function sync() {
      if (note) note.classList.toggle('on', document.documentElement.lang !== 'en');
    }
    new MutationObserver(sync).observe(document.documentElement, { attributes: true, attributeFilter: ['lang'] });
    if (typeof initLang === 'function') initLang({ geo: false });
    sync();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build);
  else build();
})();
