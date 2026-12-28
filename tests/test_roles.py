"""Every source is a venue or a reference; only venues become steps of a route."""
import gzip
import json
from pathlib import Path

import pytest

from coinnect.routing import roles
from coinnect.routing.engine import Edge, build_public_quote

FIX = Path(__file__).parent / "fixtures"
NAMES = json.loads((FIX / "source_names.json").read_text())

MATRIX = ("usd-mxn usd-inr usd-php usd-ngn usd-brl usd-cop usd-pkr usd-bdt usd-kes usd-ghs eur-mxn eur-ngn "
          "eur-php eur-inr eur-try gbp-inr gbp-php gbp-ngn gbp-pkr aed-inr aed-php aed-pkr cad-php cad-inr "
          "usd-pyg usd-uyu usd-clp usd-ars usd-pen usd-ves cad-mxn eur-usd").split()
HUBS = {"USDT", "USDC", "DAI", "BTC", "ETH"}


def _edges():
    rows = json.load(gzip.open(FIX / "edges_matrix_20261202.json.gz", "rt"))
    return [Edge(f, t, v, fee, mins, instructions=ins, exchange_rate=rate, min_amount=mn, max_amount=mx)
            for f, t, v, fee, mins, rate, mn, mx, ins in rows]


def test_every_recorded_source_has_a_role():
    assert [n for n in NAMES if roles.role_of(n) == roles.UNCLASSIFIED] == []


@pytest.mark.parametrize("name", ["BCCh (CL)", "Banxico FIX (MX)", "Banxico (MX)", "Bank of Canada (CA)", "BanRep (CO)",
                                  "Coinpaprika", "CoinLore", "CoinGecko (market)", "Market rate", "ECB (reference)",
                                  "Yadio (P2P)", "ripio (AR)"])
def test_reference_sources_are_not_executable(name):
    assert roles.role_of(name) == roles.REFERENCE
    assert not roles.is_executable(name)


@pytest.mark.parametrize("name", ["Kraken", "Bitso", "Global66", "Wise", "CriptoYa bybitp2p (CLP)", "bybitp2p (CriptoYa)",
                                  "Binance P2P (live)", "Revolut", "Mercado Bitcoin (BR)"])
def test_venues_are_executable(name):
    assert roles.role_of(name) == roles.VENUE and roles.is_executable(name)


def test_unclassified_fails_closed():
    assert roles.role_of("Brand New Adapter") == roles.UNCLASSIFIED
    assert not roles.is_executable("Brand New Adapter")


def test_reference_edge_never_becomes_a_step():
    # a free reference conversion looks cheaper than any real one; it must not win
    edges = [
        Edge("USD", "CLP", "BCCh (CL)", 0.0, 1, exchange_rate=1000.0),
        Edge("USD", "CLP", "Global66", 1.5, 60, exchange_rate=1000.0),
        Edge("USD", "MXN", "Banxico FIX (MX)", 0.0, 1, exchange_rate=18.0),
        Edge("MXN", "USDT", "Bitso", 0.5, 5, exchange_rate=0.055),
        Edge("USDT", "CLP", "CriptoYa bybitp2p (CLP)", 0.5, 10, exchange_rate=1000.0),
    ]
    q, _ = build_public_quote(edges, "USD", "CLP", 500.0)
    assert [s.via for r in q.routes for s in r.steps] == ["Global66"]
    assert q.routes[0].label == "Cheapest"


def test_no_fiat_in_the_middle_of_a_route():
    edges = [
        Edge("USD", "MXN", "Revolut", 0.5, 60, exchange_rate=18.0),
        Edge("MXN", "CLP", "Wise", 0.5, 60, exchange_rate=50.0),
        Edge("USD", "USDT", "Kraken", 0.1, 5, exchange_rate=1.0),
        Edge("USDT", "CLP", "Bitso", 0.4, 5, exchange_rate=1000.0),
    ]
    q, _ = build_public_quote(edges, "USD", "CLP", 500.0)
    assert [[s.via for s in r.steps] for r in q.routes] == [["Kraken", "Bitso"]]


def test_zero_executable_routes_is_empty_not_reference():
    edges = [Edge("USD", "CLP", "BCCh (CL)", 0.0, 1, exchange_rate=1000.0)]
    q, _ = build_public_quote(edges, "USD", "CLP", 500.0)
    assert q.routes == []


@pytest.mark.parametrize("pair", MATRIX)
def test_matrix_both_directions_only_executable_steps(pair):
    a, b = pair.upper().split("-")
    edges = _edges()
    for f, t in ((a, b), (b, a)):
        q, _ = build_public_quote(edges, f, t, 500.0)
        for r in q.routes:
            for i, s in enumerate(r.steps):
                assert roles.is_executable(s.via), (f, t, s.via)
                if i:
                    assert s.from_currency in HUBS, (f, t, [x.via for x in r.steps])
        if q.routes:
            most = max(r.they_receive for r in q.routes)
            assert [r.they_receive for r in q.routes if r.label == "Cheapest"] == [most]
            assert q.routes[0].they_receive * 1.001 > most * 0.999      # first: the most, or a simpler one next to it


def test_cheapest_is_the_route_that_delivers_the_most():
    # fee 0 but a poor rate (fee carried inside the rate) must not beat a route that delivers more
    edges = [
        Edge("USD", "USDT", "Kraken", 0.0, 5, exchange_rate=1.0),
        Edge("USDT", "MXN", "CriptoYa saldo (MXN)", 0.0, 5, exchange_rate=17.0),
        Edge("USD", "USDT", "Binance", 0.2, 5, exchange_rate=1.0),
        Edge("USDT", "MXN", "Bitso", 0.2, 5, exchange_rate=19.0),
    ]
    q, _ = build_public_quote(edges, "USD", "MXN", 500.0)
    best = q.routes[0]
    assert best.label == "Cheapest"
    assert best.they_receive == max(r.they_receive for r in q.routes)
