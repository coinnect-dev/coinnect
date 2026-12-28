"""Count routes that contain a step that is not a venue, over a matrix of corridors.

usage: corridor_matrix.py <src-dir-of-engine-under-test> <edges.json> [<src-dir-whose-roles.py-classifies>]
edges.json is a recorded list of [from, to, via, fee_pct, minutes, rate, min, max, instructions].
"""
import collections
import json
import sys

src, edges_path = sys.argv[1], sys.argv[2]
sys.path.insert(0, src)
from coinnect.routing.engine import Edge, build_public_quote  # noqa: E402
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location("roles_for_matrix", (sys.argv[3] if len(sys.argv) > 3 else src) + "/coinnect/routing/roles.py")
roles = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(roles)
CRYPTO_HUBS_ = frozenset({"USDT", "USDC", "DAI", "BTC", "ETH"})

BASE = ("usd-mxn usd-inr usd-php usd-ngn usd-brl usd-cop usd-pkr usd-bdt usd-kes usd-ghs eur-mxn eur-ngn eur-php "
        "eur-inr eur-try gbp-inr gbp-php gbp-ngn gbp-pkr aed-inr aed-php aed-pkr cad-php cad-inr usd-pyg usd-uyu "
        "usd-clp usd-ars usd-pen usd-ves cad-mxn eur-usd").split()
PAIRS = []
for p in BASE:
    a, b = p.upper().split("-")
    for x in ((a, b), (b, a)):
        if x not in PAIRS:
            PAIRS.append(x)

edges = [Edge(f, t, v, fee, mins, instructions=ins, exchange_rate=rate, min_amount=mn, max_amount=mx) for f, t, v, fee, mins, rate, mn, mx, ins in json.load(open(edges_path))]
bad = collections.Counter()
bad_routes = total = corridors_bad = 0
empty = []
for f, t in PAIRS:
    q, _ = build_public_quote(edges, f, t, 500.0)
    total += len(q.routes)
    hit = False
    if not q.routes:
        empty.append(f"{f}->{t}")
    for r in q.routes:
        names = [s.via for s in r.steps if roles.role_of(s.via) != roles.VENUE]
        fiat_mid = [s.from_currency for s in r.steps[1:] if s.from_currency not in CRYPTO_HUBS_]
        if names or fiat_mid:
            bad_routes += 1
            hit = True
            for n in names:
                bad[n] += 1
            for c in fiat_mid:
                bad["<fiat mid-hop " + c + ">"] += 1
    corridors_bad += hit
print(f"corridors {len(PAIRS)}  routes {total}  routes_with_non_executable_step {bad_routes}  corridors_affected {corridors_bad}")
print("by source:", dict(bad.most_common()))
print("corridors with zero routes:", len(empty), empty[:40])
