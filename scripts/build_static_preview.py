#!/usr/bin/env python3
"""Build a static, private preview of the Coinnect pages from the working tree, with a data snapshot.

Used before a visible change reaches coinnect.bot: the preview goes to a private link
(https://demo.koa.dev/<dir>-<token>/) and waits for the owner's approve / not approve.

- Copies home.html (as index.html), sources.html, about.html and the whole static/ folder.
- Rewrites absolute /static/ paths to relative ones (the preview lives in a sub-folder).
- Points /docs, /whitepaper, /privacy to the live site; drops the analytics tag; adds noindex.
- Answers /v1/quote and /v1/providers/status from snapshot JSON files (static/preview-shim.js),
  scaling amounts linearly from the captured amount, and shows a ribbon saying so.

Usage:
  python3 scripts/build_static_preview.py --data <dir with quote-FROM-TO.json + providers-status.json> \
      --out <empty dir> --captured "9 Dec 2026, 21:30 UTC"
"""
import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src/coinnect/static"

SHIM = r"""/* Preview only: answers the API from a snapshot. Never shipped to coinnect.bot. */
(function () {
  var real = window.fetch.bind(window), C = window.COINNECT_PREVIEW || {};
  function json(body, status) { return Promise.resolve(new Response(JSON.stringify(body), { status: status || 200, headers: { 'Content-Type': 'application/json' } })); }
  window.fetch = function (input, init) {
    var u = typeof input === 'string' ? input : input.url;
    if (u.indexOf('/v1/quote?') === 0) {
      var q = new URLSearchParams(u.split('?')[1]), f = q.get('from'), t = q.get('to'), a = parseFloat(q.get('amount'));
      return real('data/quote-' + f + '-' + t + '.json').then(function (r) {
        if (!r.ok) return json({ detail: 'not in this preview snapshot' }, 404);
        return r.json().then(function (d) {
          var k = a / d.amount;
          d.routes = d.routes.filter(function (r) { var s = r.steps[0]; return !s.max_amount || a <= s.max_amount; }).map(function (r) {
            r.you_send = a; r.they_receive = r.they_receive * k; return r;
          });
          d.amount = a; return json(d);
        });
      });
    }
    if (u.indexOf('/v1/providers/status') === 0) return real('data/providers-status.json');
    if (u.indexOf('/v1/keys') === 0) return json({ detail: 'preview' }, 503);
    return real(input, init);
  };
})();
"""


def rewrite(html: str, captured: str, corridors: list[str]) -> str:
    html = re.sub(r'<script defer src="https://stats\.ndns\.club[^>]*></script>', "", html)
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    html = html.replace('href="/manifest.json"', 'href="static/manifest.json"')
    for page, target in (("/sources", "sources.html"), ("/about", "about.html")):
        html = html.replace(f'href="{page}"', f'href="{target}"').replace(f'href="{page}#', f'href="{target}#')
    html = html.replace('href="/#', 'href="index.html#').replace('href="/"', 'href="index.html"')
    for page in ("/docs", "/whitepaper", "/privacy", "/llms.txt"):
        html = html.replace(f'href="{page}', f'href="https://coinnect.bot{page}')
    html = html.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
    if 'src="static/site.js' in html:
        cfg = json.dumps({"captured": captured, "corridors": corridors})
        html = html.replace('<script src="static/site.js', f'<script>window.COINNECT_PREVIEW={cfg};</script>\n<script src="static/preview-shim.js"></script>\n<script src="static/site.js', 1)
        ribbon = (f'<div class="preview-ribbon" role="note" title="Corridors in this snapshot: {", ".join(corridors)}. '
                  f'Other amounts are scaled from 500.">Preview, not live \u00b7 rates captured {captured} \u00b7 {len(corridors)} corridors</div>')
        html = re.sub(r"(<body[^>]*>)", r"\1\n" + ribbon.replace("\\", "\\\\"), html, count=1)
    return html


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--captured", required=True)
    a = ap.parse_args()
    out = a.out
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(STATIC, out / "static", ignore=shutil.ignore_patterns("*.html", "__pycache__", "admin*"))
    (out / "static/preview-shim.js").write_text(SHIM)
    js = (out / "static/site.js").read_text().replace("'/static/i18n/site/'", "'static/i18n/site/'")
    (out / "static/site.js").write_text(js)
    fonts = out / "static/fonts/fonts.css"
    fonts.write_text(fonts.read_text().replace("/static/fonts/", ""))
    shutil.copytree(a.data, out / "data")
    corridors = sorted(p.stem.removeprefix("quote-") for p in (out / "data").glob("quote-*.json"))
    status = json.loads((out / "data/providers-status.json").read_text())
    live = str((status.get("summary") or {}).get("live_fresh", "Dozens of"))
    pages = {"index.html": "home.html", "sources.html": "sources.html", "about.html": "about.html"}
    for dst, src in pages.items():
        html = (STATIC / src).read_text().replace("{{LIVE_SOURCES}}", live)
        (out / dst).write_text(rewrite(html, a.captured, corridors))
    print(f"preview built in {out}: {', '.join(pages)} + {len(corridors)} corridors")


if __name__ == "__main__":
    main()
