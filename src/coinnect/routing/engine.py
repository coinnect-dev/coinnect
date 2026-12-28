"""
Route engine — finds cheapest/fastest paths between currencies.
Uses Dijkstra on a live currency graph built from exchange rates.
"""

import copy
import re
import heapq
from dataclasses import dataclass
from datetime import datetime, UTC

from coinnect.routing.chains import hop_ok, is_dex
from coinnect.routing.fiat_access import FIAT_HUBS, leg_offered, venue_access, venue_serves
from coinnect.routing.roles import REFERENCE, REFERENCE_NAMES, is_executable, role_of


@dataclass
class Step:
    step: int
    from_currency: str
    to_currency: str
    via: str
    fee_pct: float
    estimated_minutes: int
    instructions: str
    exchange_rate: float = 1.0
    min_amount: float = 0.01
    max_amount: float = 1_000_000.0


@dataclass
class Route:
    rank: int
    label: str
    total_cost_pct: float
    total_time_minutes: int
    you_send: float
    they_receive: float
    they_receive_currency: str
    steps: list[Step]
    access_first: bool = False   # first because every sender step is confirmed, though another delivers more


@dataclass
class QuoteResult:
    from_currency: str
    to_currency: str
    amount: float
    generated_at: datetime
    routes: list[Route]


@dataclass(slots=True)
class Edge:
    """A single conversion step between two currencies via an exchange."""
    from_currency: str
    to_currency: str
    via: str           # exchange name
    fee_pct: float     # total cost as percentage (fee + spread)
    estimated_minutes: int
    instructions: str = ""
    exchange_rate: float = 1.0  # units of to_currency per 1 from_currency
    min_amount: float = 0.01    # minimum send amount in from_currency
    max_amount: float = 1_000_000.0  # maximum send amount in from_currency
    network: str = ""   # chain a DEX leg runs on ("base", "arbitrum", ...); "" for everything else


# Currencies a route may pass *through*. The ~6,000 altcoins on the exchanges stay
# usable as a route's source or destination, but exploring them as intermediates
# multiplied routing CPU by ~50x and never produced a route that was returned.
# Currencies of comprehensively sanctioned countries are left out on purpose.
CRYPTO_HUBS = frozenset({"USDT", "USDC", "DAI", "BTC", "ETH"})
ROUTING_HUBS = CRYPTO_HUBS | FIAT_HUBS

# Which sources are venues and which are published rates lives in routing/roles.py.
# REFERENCE_PROVIDERS stays as the set of reference names for modules that read it (fusion).
REFERENCE_PROVIDERS = REFERENCE_NAMES


def is_reference_provider(via: str) -> bool:
    return role_of(via) == REFERENCE


# What an Edge carries when its source states no limit. They are "no limit", not 0.01 BTC or 1,000,000 rupiah.
UNSET_MIN, UNSET_MAX = 0.01, 1_000_000.0


def fits(edge: Edge, amount: float) -> bool:
    """Does the venue take this much? ``amount`` is in the edge's own from_currency (max_amount=0: no limit)."""
    return ((edge.min_amount == UNSET_MIN or amount >= edge.min_amount)
            and (edge.max_amount in (0, UNSET_MAX) or amount <= edge.max_amount))


def routable_edges(edges: list[Edge], start: str, end: str) -> list[Edge]:
    """Keep only edges whose currencies are hubs or this query's endpoints."""
    allowed = ROUTING_HUBS | {start, end}
    return [e for e in edges if e.from_currency in allowed and e.to_currency in allowed]


def executable_edges(edges: list[Edge], start: str, end: str) -> list[Edge]:
    """Edges a person can execute: the source is a venue, and the currencies in the
    middle of a route are crypto hubs (fiat only at the two ends of the corridor)."""
    return [
        e for e in edges
        if is_executable(e.via)
        and leg_offered(e.via, e.from_currency, e.to_currency)
        # every step is the sender's, except the last one when it pays out the receiver's currency
        and ((e.to_currency == end and end in FIAT_HUBS) or venue_serves(e.via, start))
        and (e.from_currency == start or e.from_currency in CRYPTO_HUBS)
        and (e.to_currency == end or e.to_currency in CRYPTO_HUBS)
    ]


def build_graph(edges: list[Edge]) -> dict[str, list[Edge]]:
    """Build adjacency list from edges."""
    graph: dict[str, list[Edge]] = {}
    for edge in edges:
        graph.setdefault(edge.from_currency, []).append(edge)
    return graph


def _dijkstra(
    graph: dict[str, list[Edge]],
    start: str,
    end: str,
    amount: float,
    optimize: str = "cost",  # "cost" or "time"
    max_routes: int = 5,
    max_steps: int = 4,
) -> list[tuple[float, float, list[Edge]]]:
    """Single Dijkstra run optimizing by cost or time."""
    tie_breaker = 0
    heap = [(0.0, tie_breaker, 0, start, amount, [])]
    results = []
    visited_states: dict[tuple, float] = {}
    iterations = 0
    max_iterations = 100_000  # safety cap: heap pops

    while heap and len(results) < max_routes and iterations < max_iterations:
        priority, _, steps, curr, curr_amount, path = heapq.heappop(heap)
        iterations += 1

        # K-shortest-paths: only prune exact duplicates (same currency, same
        # provider set, same step count). This lets different exchange combinations
        # through the same intermediate currency all get explored.
        path_vias = frozenset(e.via for e in path)
        state = (curr, path_vias)
        if state in visited_states and visited_states[state] <= priority:
            continue
        visited_states[state] = priority

        if curr == end and path:
            if is_dex(path[-1]):
                continue  # a DEX leg must be followed by a venue that takes the token
            # Compound cost: 1 - product((1 - fee_i/100)) — per MRP spec
            product = 1.0
            for e in path:
                product *= (1 - e.fee_pct / 100)
            total_cost = (1 - product) * 100
            results.append((total_cost, curr_amount, path))
            continue

        if steps >= max_steps:
            continue

        for edge in graph.get(curr, []):
            # Skip if this exchange was already used in the path (no circular routes).
            # A set lookup instead of scanning the path for every edge (py-spy,
            # 2026-11-07: this test and the frozenset above were ~31 % of CPU).
            if edge.via in path_vias:
                continue
            # Nor back through a currency already held (USD > USDT > USDC > USDT ...).
            if edge.to_currency == start or any(edge.to_currency == e.to_currency for e in path):
                continue
            if not hop_ok(path[-1] if path else None, edge):
                continue
            if not fits(edge, curr_amount):
                continue
            new_priority = priority + (edge.fee_pct if optimize == "cost" else edge.estimated_minutes)
            new_amount = curr_amount * edge.exchange_rate * (1 - edge.fee_pct / 100)
            tie_breaker += 1
            heapq.heappush(heap, (
                new_priority,
                tie_breaker,
                steps + 1,
                edge.to_currency,
                new_amount,
                path + [edge],
            ))

    return results


def find_routes(
    graph: dict[str, list[Edge]],
    start: str,
    end: str,
    amount: float,
    max_routes: int = 30,
    max_steps: int = 4,
    extra: list[tuple[float, float, list[Edge]]] | None = None,
) -> list[tuple[float, float, list[Edge]]]:
    """
    Find diverse routes — collects ALL direct single-step routes, then uses
    Dijkstra for multi-step paths (cost and time optimized). Merges and deduplicates.
    Returns list of (total_cost_pct, amount_received, path).

    All direct routes are always included (so baseline providers like WU/MG
    always appear). The max_routes cap only trims multi-step combinations.
    """
    # 1. All direct routes (single-step, any provider) — ALL included, sorted by cost
    direct: list[tuple[float, float, list[Edge]]] = []
    for edge in graph.get(start, []):
        if edge.to_currency == end and fits(edge, amount):
            received = amount * edge.exchange_rate * (1 - edge.fee_pct / 100)
            direct.append((edge.fee_pct, received, [edge]))
    direct.sort(key=lambda x: x[0])

    # 2. Multi-step routes via Dijkstra (max_steps >= 2)
    by_cost = _dijkstra(graph, start, end, amount, optimize="cost", max_routes=8, max_steps=max_steps)
    by_time = _dijkstra(graph, start, end, amount, optimize="time", max_routes=5, max_steps=max_steps)
    multi_step = [r for r in by_cost + by_time if len(r[2]) > 1]

    # 3. Merge, deduplicating by path signature
    #    Direct routes go first (all of them), then multi-step up to max_routes total
    seen: set[tuple] = set()
    merged = []
    for cost, received, path in direct:
        sig = tuple((e.from_currency, e.to_currency, e.via) for e in path)
        if sig not in seen:
            seen.add(sig)
            merged.append((cost, received, path))

    for cost, received, path in (extra or []):
        sig = tuple((e.from_currency, e.to_currency, e.via) for e in path)
        if sig not in seen:
            seen.add(sig)
            merged.append((cost, received, path))

    for cost, received, path in multi_step:
        if len(merged) >= max_routes:
            break
        sig = tuple((e.from_currency, e.to_currency, e.via) for e in path)
        if sig not in seen:
            seen.add(sig)
            merged.append((cost, received, path))

    return merged


def _offer(via: str) -> str:
    """'saldo (CriptoYa)' and 'CriptoYa saldo (MXN)' are the same offer; any other name is its own."""
    low = via.lower()
    return "criptoya:" + re.sub(r"\(.*?\)|criptoya", "", low).strip() if "criptoya" in low else via


# What each extra step has to add before its route goes first. Every step on another venue means one more
# withdrawal and one more network fee, and neither is in our figures: about 1 to 2 USDT, which on 500 is
# 0.2 to 0.4 %. A gain below that is not a real gain (EUR to MXN through BTC, +0.13 %, 2026-12-28).
WORTH_A_STEP = 0.003


def _simpler_first(routes: list[Route]) -> list[Route]:
    """Most received first, except that a route goes before a simpler one only when it adds WORTH_A_STEP for each extra step."""
    left, out = sorted(routes, key=lambda r: -r.they_receive), []
    while left:
        pick = left[0]
        while simpler := next((r for r in left if (extra := len(pick.steps) - len(r.steps)) > 0
                               and r.they_receive * (1 + WORTH_A_STEP * extra) > pick.they_receive), None):
            pick = simpler
        left.remove(pick)
        out.append(pick)
    return out


# How much more a route has to deliver to be first when we could not confirm that every exchange the sender uses takes
# people from their country. If one does not, the sender finds out after signing up and has no route at all; 1 % is also
# more than the network and bank fees our figures leave out, so a smaller lead may not be one.
WORTH_AN_UNKNOWN = 0.01


def _unconfirmed(via: str, start: str, to_currency: str) -> bool:
    """The sender takes every step that ends in a coin; the payout is the receiver's. Transfer services do not sell coins."""
    return to_currency not in FIAT_HUBS and venue_access(via, start) == "unconfirmed"


def _usable_first(routes: list[Route]) -> list[Route]:
    """Give the first place to the best route with every sender's step confirmed, unless the unconfirmed one adds WORTH_AN_UNKNOWN."""
    def unknown(r: Route) -> bool:
        return any(_unconfirmed(s.via, r.steps[0].from_currency, s.to_currency) for s in r.steps)
    if routes and unknown(routes[0]):
        known = next((r for r in routes if not unknown(r)), None)
        if known and known.they_receive * (1 + WORTH_AN_UNKNOWN) > routes[0].they_receive:
            return [known] + [r for r in routes if r is not known]
    return routes


def _amount_valid(edges: list[Edge], amount: float, start: str) -> list[Edge]:
    """Edges leaving ``start`` that accept this amount, plus every other edge, order kept.

    A later step is measured against what arrives at it, in its own currency, while routing."""
    return [e for e in edges if e.from_currency != start or fits(e, amount)]


def build_quote(
    edges: list[Edge],
    from_currency: str,
    to_currency: str,
    amount: float,
) -> QuoteResult:
    graph = build_graph(routable_edges(_amount_valid(edges, amount, from_currency), from_currency, to_currency))
    return _quote_from_graph(graph, from_currency, to_currency, amount)


def dex_routes(edges: list[Edge], start: str, end: str, amount: float, keep: int = 4) -> list[tuple[float, float, list[Edge]]]:
    """Best route through each DEX leg: <= 2 venue steps in, the swap, <= 2 venue steps out.

    A cheaper all-venue route usually wins the general search and would crowd every DEX route out, so
    they are searched on their own. Amounts follow the same rule as every edge, rate * (1 - fee_pct/100):
    for a DEX edge the rate is the quoted out/in (pool fee and price impact are inside it) and fee_pct is
    network gas only, so nothing is counted twice. Only hops that hop_ok() allows are built, so each venue next to
    the swap can really send or take that token on that chain.
    """
    dex = [e for e in edges if is_dex(e)]
    if not dex:
        return []
    plain_edges = [e for e in edges if not is_dex(e)]
    out = []
    for d in dex:
        # only venues that can send / take this token on this chain may sit next to the swap
        g_in = build_graph([e for e in plain_edges if e.to_currency != d.from_currency or hop_ok(e, d)])
        g_out = build_graph([e for e in plain_edges if e.from_currency != d.to_currency or hop_ok(d, e)])
        pre = next((r for r in _dijkstra(g_in, start, d.from_currency, amount, max_routes=8, max_steps=2)
                    if hop_ok(r[2][-1], d)), None)
        if not pre or not fits(d, pre[1]):
            continue
        used = {e.via for e in pre[2]}
        post = next((r for r in _dijkstra(g_out, d.to_currency, end, pre[1] * d.exchange_rate * (1 - d.fee_pct / 100), max_routes=8, max_steps=2)
                     if hop_ok(d, r[2][0]) and not used & {e.via for e in r[2]}), None)
        if not post:
            continue
        path = pre[2] + [d] + post[2]
        if len({start, *(e.to_currency for e in path)}) <= len(path):
            continue  # passes twice through one currency
        # defensive: every neighbouring pair of the finished route must be allowed (chain support, no DEX first/last)
        if not all(hop_ok(path[i - 1] if i else None, e) for i, e in enumerate(path)) or is_dex(path[-1]):
            continue
        received = amount
        product = 1.0
        for e in path:
            received *= e.exchange_rate * (1 - e.fee_pct / 100)
            product *= 1 - e.fee_pct / 100
        out.append(((1 - product) * 100, received, path))
    out.sort(key=lambda r: r[0])
    return out[:keep]


def most_received(allowed: list[Edge], start: str, end: str, amount: float, keep: int = 8,
                  max_steps: int = 3) -> list[tuple[float, float, list[Edge]]]:
    """The venue routes that deliver the most, found by the amount itself.

    The general search explores by fee, and a venue's price is not in its fee: a route with a worse fee and a better
    price was never reached, so the one called Cheapest could be beaten by another in the same data (2.6 % on
    BRL to USD, 2026-12-28). Here each step keeps the ``keep`` best partial routes per currency, with no venue twice.
    ``allowed`` is what executable_edges() let through: venues only, and only where they serve the sender."""
    # No DEX leg enters here (they come from dex_routes), and hop_ok() only constrains DEX legs.
    graph = build_graph([e for e in allowed if not is_dex(e)])
    layer: dict[str, list[tuple[float, list[Edge]]]] = {start: [(amount, [])]}
    done: list[tuple[float, list[Edge]]] = []
    for _ in range(max_steps):
        following: dict[str, list[tuple[float, list[Edge]]]] = {}
        for curr, partials in layer.items():
            for held, path in partials:
                used = {e.via for e in path}
                seen = {start} | {e.to_currency for e in path}
                for e in graph.get(curr, []):
                    if e.via in used or e.to_currency in seen or not fits(e, held):
                        continue
                    got = held * e.exchange_rate * (1 - e.fee_pct / 100)
                    (done if e.to_currency == end else following.setdefault(e.to_currency, [])).append((got, path + [e]))
        layer = {c: heapq.nlargest(keep, ps, key=lambda p: p[0]) for c, ps in following.items()}
    out = []
    for got, path in heapq.nlargest(keep, done, key=lambda p: p[0]):
        product = 1.0
        for e in path:
            product *= 1 - e.fee_pct / 100
        out.append(((1 - product) * 100, got, path))
    return out


def _quote_from_graph(
    graph: dict[str, list[Edge]],
    from_currency: str,
    to_currency: str,
    amount: float,
    extra: list[tuple[float, float, list[Edge]]] | None = None,
) -> QuoteResult:
    raw_routes = find_routes(graph, from_currency, to_currency, amount, extra=extra)

    if not raw_routes:
        return QuoteResult(
            from_currency=from_currency,
            to_currency=to_currency,
            amount=amount,
            generated_at=datetime.now(UTC),
            routes=[],
        )

    # Identify special routes
    cheapest_idx = min(range(len(raw_routes)), key=lambda i: raw_routes[i][0])
    fastest_idx = min(range(len(raw_routes)), key=lambda i: sum(e.estimated_minutes for e in raw_routes[i][2]))

    label_by_idx = {cheapest_idx: "Cheapest"}
    if fastest_idx != cheapest_idx:
        label_by_idx[fastest_idx] = "Fastest"

    # Rank every route by cost (ascending), labelling Cheapest/Fastest wherever
    # they land and the rest as Option N — keeps result.routes sorted by
    # total_cost_pct regardless of which routes are featured.
    sorted_indices = sorted(range(len(raw_routes)), key=lambda i: raw_routes[i][0])
    all_ordered = []
    option_n = 0
    for idx in sorted_indices:
        if idx in label_by_idx:
            all_ordered.append((idx, label_by_idx[idx]))
        else:
            option_n += 1
            all_ordered.append((idx, f"Option {option_n}"))

    routes = []
    for rank, (raw_idx, label) in enumerate(all_ordered, start=1):
        total_cost, received, path = raw_routes[raw_idx]
        total_minutes = sum(e.estimated_minutes for e in path)
        steps = [
            Step(
                step=j + 1,
                from_currency=e.from_currency,
                to_currency=e.to_currency,
                via=e.via,
                fee_pct=e.fee_pct,
                estimated_minutes=e.estimated_minutes,
                instructions=e.instructions or f"Convert {e.from_currency} to {e.to_currency} via {e.via}",
                exchange_rate=e.exchange_rate,
                min_amount=e.min_amount,
                max_amount=e.max_amount,
            )
            for j, e in enumerate(path)
        ]
        routes.append(Route(
            rank=rank,
            label=label,
            total_cost_pct=round(total_cost, 2),
            total_time_minutes=total_minutes,
            you_send=amount,
            # crypto keeps 8 decimals (2 turned every small BTC amount into 0.01); fiat stays at 2
            they_receive=round(received, 8 if to_currency in CRYPTO_HUBS and received < 100 else 2),
            they_receive_currency=to_currency,
            steps=steps,
        ))

    return QuoteResult(
        from_currency=from_currency,
        to_currency=to_currency,
        amount=amount,
        generated_at=datetime.now(UTC),
        routes=routes,
    )


def build_public_quote(
    edges: list[Edge],
    from_currency: str,
    to_currency: str,
    amount: float,
) -> tuple[QuoteResult, tuple[float, float | None] | None]:
    """The routes users see, plus the (min, max) amount range of the valid edges.

    CPU-bound: call it off the event loop.
    """
    _raw, public, amount_range = build_raw_and_public_quote(edges, from_currency, to_currency, amount)
    return public, amount_range


def build_raw_and_public_quote(
    edges: list[Edge],
    from_currency: str,
    to_currency: str,
    amount: float,
) -> tuple[QuoteResult, QuoteResult, tuple[float, float | None] | None]:
    """build_quote() and build_public_quote() of the same input in one go.

    The public quote's first pass *is* build_quote() of the same edges, so the
    refresh, which needs both for every tracked corridor, routed it twice. The raw
    result is copied before the public one relabels and filters its routes.
    """
    # Filter the full edge list once (amount, then hubs/endpoints) and derive both
    # graphs from it. The filters keep order and commute with the reference-provider
    # filter, so this equals two build_quote() calls without three full passes each.
    valid = _amount_valid(edges, amount, from_currency)
    routable = routable_edges(valid, from_currency, to_currency)
    result = _quote_from_graph(build_graph(routable), from_currency, to_currency, amount)
    raw = copy.deepcopy(result)
    # What a person can do end to end: venues only, and a hop may pass through crypto
    # hubs but never through a third fiat currency the sender does not hold.
    execs = executable_edges(routable, from_currency, to_currency)
    result = _quote_from_graph(build_graph(execs), from_currency, to_currency, amount,
                               extra=dex_routes(execs, from_currency, to_currency, amount)
                               + most_received(execs, from_currency, to_currency, amount)
                               # searched on their own: one unconfirmed exchange with a good price took every place
                               # and Coinbase, which serves the US, was never shown (USD to MXN, 2026-12-28)
                               + most_received([e for e in execs if not _unconfirmed(e.via, from_currency, e.to_currency)],
                                               from_currency, to_currency, amount, keep=4))
    routes = [r for r in result.routes if r.they_receive > 0]
    # Same amount in, same currency out: the cheapest route is the one that delivers the most. The
    # fee percentage alone cannot rank them, because some venues (CriptoYa) carry their fee inside the rate.
    routes.sort(key=lambda r: (-r.they_receive, r.total_cost_pct))
    # Two adapters read CriptoYa and name its venues differently: the same offer is one way to send, not two.
    seen: set[tuple] = set()
    routes = [r for r in routes if (k := tuple((_offer(s.via), s.to_currency) for s in r.steps)) not in seen and not seen.add(k)]
    # Every label is written again: the ones that came in were given by fee, before this sort.
    cheapest = routes[0] if routes else None
    fastest = min(routes, key=lambda r: r.total_time_minutes, default=None)
    simpler = _simpler_first(routes)
    routes = _usable_first(simpler)
    for i, route in enumerate(routes):
        route.rank = i + 1
        route.access_first = not i and route is not simpler[0]
        route.label = ("Cheapest" if route is cheapest else "Fastest" if route is fastest
                       else f"Option {i + 1}" if i else "Fewer steps" if route is simpler[0] else "Sender access confirmed")
    result.routes = routes

    amount_range = None
    if valid:
        first = [e for e in valid if e.from_currency == from_currency] or valid
        no_max = any(e.max_amount in (0, UNSET_MAX) for e in first)
        amount_range = (min(e.min_amount for e in first), None if no_max else max(e.max_amount for e in first))
    return raw, result, amount_range
