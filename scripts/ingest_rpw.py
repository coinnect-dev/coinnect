#!/usr/bin/env python3
"""Extract the latest quarter of World Bank Remittance Prices Worldwide (RPW)
into the small versioned CSV that remittance_adapter.py reads.

    python3 scripts/ingest_rpw.py /path/to/rpw_dataset_2011_2025_q1.xlsx
    python3 scripts/ingest_rpw.py latest_quarter_rows.csv      # pre-extracted rows

The 49 MB xlsx is never committed; only src/coinnect/data/rpw_<period>.csv.
Output columns: from_ccy,to_ccy,firm,cost_pct,n,min_pct,max_pct,minutes
cost_pct = median of "cc1 total cost %" (cost of sending the equivalent of
US$200) over every quote of that firm in that corridor, all payment
instruments and access points mixed (cash, card, bank, mobile money).
Source: World Bank, Remittance Prices Worldwide, https://remittanceprices.worldbank.org
"""
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

SHEET = "Dataset (from Q2 2016)"
OUT_DIR = Path(__file__).resolve().parent.parent / "src" / "coinnect" / "data"

EUR = "AUT BEL BGR CYP DEU ESP EST FIN FRA GRC HRV IRL ITA KSV LTU LUX LVA MLT NLD PRT SVK SVN".split()
CCY = {c: "EUR" for c in EUR}
CCY.update({
    # RPW sending countries not in the euro area
    "USA": "USD", "GBR": "GBP", "AUS": "AUD", "CAN": "CAD", "ZAF": "ZAR", "NZL": "NZD",
    "SGP": "SGD", "MYS": "MYR", "KWT": "KWD", "JPN": "JPY", "ARE": "AED", "THA": "THB",
    "SAU": "SAR", "KEN": "KES", "NOR": "NOK", "CHE": "CHF", "SWE": "SEK", "QAT": "QAR",
    "KOR": "KRW", "OMN": "OMR", "BHR": "BHD", "CZE": "CZK", "JOR": "JOD", "IND": "INR",
    "POL": "PLN", "TZA": "TZS", "BRA": "BRL", "TUR": "TRY", "CIV": "XOF", "CRI": "CRC",
    "RWA": "RWF", "GHA": "GHS", "CHL": "CLP", "SEN": "XOF", "DOM": "DOP", "ISR": "ILS",
    "CMR": "XAF", "AGO": "AOA",
    # RPW receiving countries
    "AFG": "AFN", "ALB": "ALL", "ARM": "AMD", "BGD": "BDT", "BIH": "BAM", "BOL": "BOB",
    "BWA": "BWP", "CHN": "CNY", "COD": "CDF", "COL": "COP", "COM": "KMF", "CPV": "CVE",
    "CUB": "CUP", "DZA": "DZD", "ECU": "USD", "EGY": "EGP", "ERI": "ERN", "ETH": "ETB",
    "FJI": "FJD", "GMB": "GMD", "GTM": "GTQ", "GUY": "GYD", "HND": "HNL", "HTI": "HTG",
    "HUN": "HUF", "IDN": "IDR", "JAM": "JMD", "KGZ": "KGS", "KHM": "KHR", "LAO": "LAK",
    "LBN": "LBP", "LBR": "LRD", "LKA": "LKR", "LSO": "LSL", "MAR": "MAD", "MDA": "MDL",
    "MDG": "MGA", "MEX": "MXN", "MKD": "MKD", "MLI": "XOF", "MMR": "MMK", "MOZ": "MZN",
    "MWI": "MWK", "NAM": "NAD", "NGA": "NGN", "NIC": "NIO", "NPL": "NPR", "PAK": "PKR",
    "PAN": "USD", "PER": "PEN", "PHL": "PHP", "PRY": "PYG", "PSE": "ILS", "ROU": "RON",
    "SDN": "SDG", "SLE": "SLE", "SLV": "USD", "SOM": "SOS", "SRB": "RSD", "SSD": "SSP",
    "SUR": "SRD", "SWZ": "SZL", "SYR": "SYP", "TGO": "XOF", "TJK": "TJS", "TON": "TOP",
    "TUN": "TND", "UGA": "UGX", "UKR": "UAH", "VNM": "VND", "VUT": "VUV", "WSM": "WST",
    "YEM": "YER", "ZMB": "ZMW", "ZWE": "USD",
})
# Only firms Coinnect lists as providers (compared by lowercase alphanumerics).
# Wise has its own live adapter; banks and other firms are not Coinnect providers.
FIRMS = {"westernunion", "moneygram", "remitly", "ria", "worldremit", "xoom", "sendwave",
         "paysend", "transfergo", "skrill", "mukuru", "mamamoney", "intermex", "taptapsend",
         "nala", "ofx", "revolut", "paypal", "payoneer", "xe", "currencyfair", "zinli",
         "global66", "atlanticmoney", "strike", "uphold"}
SPEED_MIN = {"Less than one hour": 60, "Same day": 720, "Next day": 1440,
             "2 days": 2880, "3-5 days": 5760, "6 days or more": 8640}


def iter_rows(path: Path):
    """Yield dicts of the sheet rows (xlsx streamed read-only, or plain CSV)."""
    if path.suffix.lower() == ".csv":
        yield from csv.DictReader(open(path, newline=""))
        return
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    it = wb[SHEET].iter_rows(values_only=True)
    head = [h for h in next(it) if h is not None]
    for r in it:
        yield dict(zip(head, r))


def aggregate(rows, period=None):
    rows = list(rows)
    period = period or max(r["period"] for r in rows)
    groups = defaultdict(list)
    skipped = 0
    dropped_negative = 0
    for r in rows:
        if r["period"] != period:
            continue
        if "".join(c for c in r["firm"].lower() if c.isalnum()) not in FIRMS:
            continue
        s, d = CCY.get(r["source_code"]), CCY.get(r["destination_code"])
        try:
            cost = float(r["cc1 total cost %"])
        except (TypeError, ValueError):
            skipped += 1
            continue
        if not s or not d or s == d:
            skipped += 1
            continue
        groups[(s, d, r["firm"].strip())].append((cost, SPEED_MIN.get(r["speed actual"], 1440)))
    out = []
    for (s, d, firm), v in sorted(groups.items()):
        costs = [c for c, _ in v]
        if statistics.median(costs) < 0:
            # Negative "total cost" = RPW artifact (e.g. official vs market FX rate), not a
            # real fee; leave the corridor to the static estimate instead of a fake 0 %.
            dropped_negative += 1
            continue
        out.append({
            "from_ccy": s, "to_ccy": d, "firm": firm,
            "cost_pct": round(statistics.median(costs), 2), "n": len(v),
            "min_pct": round(min(costs), 2), "max_pct": round(max(costs), 2),
            "minutes": int(statistics.median_low(m for _, m in v)),
        })
    print(f"dropped {dropped_negative} corridors with negative median cost")
    return period, out, skipped


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    period, out, skipped = aggregate(iter_rows(Path(argv[1])))
    if not out:
        sys.exit("no rows for the latest period: check the sheet/columns")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dest = OUT_DIR / f"rpw_{period.lower()}.csv"
    with open(dest, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"{dest}: {len(out)} (from,to,firm) corridors, period {period}, skipped {skipped} quotes")


if __name__ == "__main__":
    main(sys.argv)
