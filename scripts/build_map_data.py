#!/usr/bin/env python3
"""Build static/map-data.js: small country outlines and one label point per currency.

Source: Natural Earth 1:110m Admin 0 countries (public domain, naturalearthdata.com).
Coordinates are tenths of a degree, delta-encoded per ring: x0,y0,dx,dy,...
Usage: python3 scripts/build_map_data.py ne_110m_admin_0_countries.geojson
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src/coinnect/static/map-data.js"
EURO = "AT BE HR CY EE FI FR DE GR IE IT LV LT LU MT NL PT SK SI ES".split()
XOF = "SN CI ML BF NE BJ TG GW".split()
# currency -> countries to tint; the first one gives the label point unless POINTS says otherwise
CUR = {"USD": ["US"], "EUR": EURO, "XOF": XOF, "GBP": ["GB"]}
CUR.update({c: [c[:2]] for c in (
    "MXN CAD BRL ARS COP CLP PEN UYU BOB PYG VES DOP GTQ HNL CRC NIO JMD HTG NGN GHS KES ZAR UGX TZS EGP MAD INR PHP PKR BDT "
    "LKR NPR IDR VND THB MYR CNY JPY KRW TWD AUD NZD CHF SEK NOK DKK PLN CZK HUF RON UAH TRY AED SAR ILS GEL KZT").split()})
POINTS = {"SGD": [103.8, 1.35], "HKD": [114.2, 22.3], "EUR": [2.5, 46.5], "USD": [-98.0, 39.5], "XOF": [-14.5, 14.5]}


def simplify(pts, tol):
    if len(pts) < 5:
        return pts
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy = bx - ax, by - ay
    n = (dx * dx + dy * dy) ** 0.5
    best, idx = 0, 0
    for i, (x, y) in enumerate(pts[1:-1], 1):
        d = abs(dy * (x - ax) - dx * (y - ay)) / n if n else ((x - ax) ** 2 + (y - ay) ** 2) ** 0.5
        if d > best:
            best, idx = d, i
    if best <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[: idx + 1], tol)[:-1] + simplify(pts[idx:], tol)


def main(path):
    land, points = {}, {}
    for f in json.loads(Path(path).read_text())["features"]:
        p, g = f["properties"], f["geometry"]
        code = p["ISO_A2_EH"] if p["ISO_A2_EH"] != "-99" else p["ADM0_A3"]
        if code == "AQ":
            continue
        rings = []
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            for ring in poly:
                q = [(round(x * 10), round(y * 10)) for x, y in simplify(ring, 0.3)]
                q = [a for i, a in enumerate(q) if not i or a != q[i - 1]]
                if len(q) < 4:
                    continue
                flat, px, py = [], 0, 0
                for x, y in q[:-1]:
                    flat += [x - px, y - py]
                    px, py = x, y
                rings.append(flat)
        land[code] = land.get(code, []) + rings
        points[code] = [round(p["LABEL_X"], 1), round(p["LABEL_Y"], 1)]
    cur = {c: {"p": POINTS.get(c) or points[ccs[0]], "c": ccs} for c, ccs in CUR.items()}
    cur.update({c: {"p": POINTS[c], "c": []} for c in ("SGD", "HKD")})
    body = json.dumps({"land": land, "cur": cur}, separators=(",", ":"))
    OUT.write_text("/* Country outlines: Natural Earth 1:110m, public domain. Built by scripts/build_map_data.py */\nwindow.CoinnectMapData=" + body + ";\n", encoding="utf-8")
    print(OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main(sys.argv[1])
