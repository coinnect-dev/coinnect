"""No route goes through one currency twice, and a gain under 0.3 % is not worth an extra step (MXN to ARS, 2026-12-28)."""
import gzip
import json
from pathlib import Path

import pytest

from coinnect.routing import engine
from coinnect.routing.engine import Edge, Route, build_public_quote, build_raw_and_public_quote

FIXTURE = Path(__file__).parent / "fixtures" / "edges_matrix_20261202.json.gz"
CURRENCIES = ("USD", "MXN", "EUR", "BRL", "ARS", "INR", "PHP", "NGN", "COP", "GBP", "USDT", "BTC")


def E(a, b, via, rate, fee=0.0, minutes=10, **k):
    return Edge(a, b, via, fee, minutes, exchange_rate=rate, **k)


def routes(edges, a, b, amount):
    return build_public_quote(edges, a, b, amount)[0].routes


def swaps():
    """Swaps in both directions on every chain Kraken and Bitso support, priced to tempt a loop."""
    return [Edge(a, b, f"KyberSwap DEX ({net})", 0.001, 2, exchange_rate=1.02, min_amount=100, max_amount=10000, network=net.lower())
            for net in ("Polygon", "Solana") for a, b in (("USDT", "USDC"), ("USDC", "USDT"))]


@pytest.fixture(scope="module")
def recorded():
    rows = json.loads(gzip.open(FIXTURE, "rt").read())
    return [E(f, t, v, r, p, m, min_amount=mn, max_amount=mx) for f, t, v, p, m, r, mn, mx, _ in rows] + swaps()


@pytest.mark.parametrize("a", CURRENCIES)
def test_no_route_goes_through_a_currency_twice(recorded, a):
    usd = {e.to_currency: e.exchange_rate for e in recorded if e.via == "Market rate" and e.from_currency == "USD"} | {"USD": 1, "USDT": 1, "BTC": 1 / 60000}
    built = 0
    for b in CURRENCIES:
        if a == b:
            continue
        raw, public, _ = build_raw_and_public_quote(recorded, a, b, 500 * usd[a])
        for r in raw.routes + public.routes:
            path = [r.steps[0].from_currency] + [s.to_currency for s in r.steps]
            assert len(set(path)) == len(path), (path, [s.via for s in r.steps])
            built += 1
    assert built > 50


def live_mxn_ars():
    """The legs of the answer Miguel saw, as they were served, with the swap that made the loop."""
    return [E("MXN", "USDT", "Bitso (extra books)", 0.0503246, 0.01), E("MXN", "USDT", "Binance", 0.0502942, 0.105),
            Edge("USDT", "USDC", "KyberSwap DEX (Polygon)", 0.0006, 2, exchange_rate=0.999176, min_amount=100, max_amount=10000, network="polygon"),
            E("USDC", "USDT", "Kraken", 1.0008, 0.27), E("USDT", "ARS", "Binance P2P (live)", 1762.02), E("USDT", "ARS", "SatoshiTango", 1777.33, 1.0)
            ] + [E("MXN", "USDT", f"v{i} (CriptoYa)", 0.050, 0.0) for i in range(10)]


def test_mxn_to_ars_has_the_direct_route_and_no_loop():
    # ten P2P offers with fee 0 used to fill the search by fee before Bitso, with fee 0.01 and a better price
    r = routes(live_mxn_ars(), "MXN", "ARS", 10000)
    assert [s.via for s in r[0].steps] == ["Bitso (extra books)", "Binance P2P (live)"]
    assert all(len(x.steps) == 2 for x in r)


def _eur_mxn(btc_rate):
    """EUR to MXN directly through USDT (two steps), or through BTC first (three)."""
    return [E("EUR", "USDT", "Mexc", 1.0, 0.0, 20), E("EUR", "BTC", "Binance", 1.0, 0.0, 10), E("BTC", "USDT", "Kucoin", btc_rate, 0.0, 10),
            E("USDT", "MXN", "saldo (CriptoYa)", 20.0, 0.0, 10)]


def test_a_gain_under_the_uncounted_fees_is_not_worth_a_step():
    first, second = routes(_eur_mxn(1.0029), "EUR", "MXN", 500)[:2]
    assert (len(first.steps), first.label, first.rank) == (2, "Fewer steps", 1)
    assert (len(second.steps), second.label) == (3, "Cheapest") and second.they_receive > first.they_receive


def test_a_real_gain_still_goes_first():
    first, second = routes(_eur_mxn(1.0031), "EUR", "MXN", 500)[:2]
    assert (len(first.steps), first.label, len(second.steps)) == (3, "Cheapest", 2)


def test_fewer_steps_is_said_only_when_it_is_true():
    slow = _eur_mxn(1.0005)
    slow[0].estimated_minutes = 90          # the simpler route is not the fastest
    r = routes(slow, "EUR", "MXN", 500)
    assert [x.label for x in r[:2]] == ["Fewer steps", "Cheapest"]
    assert [x.label for x in routes(slow[:1] + slow[3:], "EUR", "MXN", 500)] == ["Cheapest"]


def test_every_extra_step_has_to_add_its_part():
    r = [Route(0, "", 0, 0, 1, got, "MXN", [None] * n) for got, n in ((100.0, 4), (99.8, 3), (99.6, 2), (99.4, 1), (90.0, 1))]
    got = engine._simpler_first(r)
    for i, a in enumerate(got):
        for b in got[i + 1:]:
            assert not (len(b.steps) < len(a.steps) and a.they_receive < b.they_receive * (1 + 0.003 * (len(a.steps) - len(b.steps))))
    assert [x.they_receive for x in got] == [99.4, 99.6, 99.8, 100.0, 90.0]
    # two extra steps have to add 0.6 %, not 0.3 %
    two = [Route(0, "", 0, 0, 1, got, "MXN", [None] * n) for got, n in ((100.5, 3), (100.0, 1))]
    assert [len(x.steps) for x in engine._simpler_first(two)] == [1, 3]
