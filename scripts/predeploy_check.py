#!/usr/bin/env python3
"""Blocking gate before a deploy: the site must not lose languages.

Fails when
  - the number of site languages in static/site.js is lower than the baseline (17) or than the
    deployed site's (fetched from the live site.js unless --offline),
  - a language file lacks a key that the English block has,
  - the home page has no language selector or lacks an hreflang alternate for a language (or x-default).
Run from the repo root: python3 scripts/predeploy_check.py [--offline]
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src/coinnect/static"
BASELINE = 17
LIVE = "https://coinnect.bot/static/site.js"


def langs_in(js: str) -> list[str]:
    m = re.search(r"var LANGS = \[(.*?)\];\s*var CODES", js, re.S)
    return re.findall(r"\['([A-Za-z-]+)',", m.group(1)) if m else []


def en_keys(js: str) -> set[str]:
    en = js.split("    en: {", 1)[1].split("    es: {", 1)[0]
    return set(re.findall(r"(?:^|, |\{)\s*([a-z0-9_]+): '", en, re.M))


def check(offline: bool = False) -> list[str]:
    problems = []
    js = (STATIC / "site.js").read_text()
    langs = langs_in(js)
    if len(langs) < BASELINE:
        problems.append(f"site.js lists {len(langs)} languages, baseline is {BASELINE}")
    if not offline:
        try:
            live = langs_in(urllib.request.urlopen(LIVE, timeout=15).read().decode())
            if live and len(langs) < len(live):
                problems.append(f"build has {len(langs)} languages, the deployed site has {len(live)}")
        except Exception as e:  # noqa: BLE001
            print(f"warning: could not read the deployed site.js ({e}); baseline only")
    keys = en_keys(js)
    for code in langs:
        if code in ("en", "es"):
            continue
        f = STATIC / "i18n/site" / f"{code}.js"
        if not f.is_file():
            problems.append(f"missing language file {f.name}")
            continue
        m = re.search(r"=\s*(\{.*\});", f.read_text(), re.S)
        have = set(json.loads(m.group(1))) if m else set()
        gone = sorted(keys - have)
        if gone:
            problems.append(f"{f.name} lacks {len(gone)} keys, e.g. {gone[:3]}")
    home = (STATIC / "home.html").read_text()
    if 'id="lang"' not in home or "<select" not in home.split('id="lang"')[0][-80:]:
        problems.append("home.html has no language selector")
    for code in langs + ["x-default"]:
        if f'hreflang="{code}"' not in home:
            problems.append(f"home.html lacks hreflang {code}")
    return problems


if __name__ == "__main__":
    probs = check("--offline" in sys.argv)
    for p in probs:
        print("FAIL:", p)
    print("predeploy check:", "FAILED" if probs else "ok")
    sys.exit(1 if probs else 0)
