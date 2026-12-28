"""
Wise adapter — estimates: Wise's published fee on top of the daily base rate (coinnect.base_rates).
Nothing is read from Wise.
"""

from coinnect import base_rates
from coinnect.routing.engine import Edge

# Fee + spread estimates per corridor — sourced from wise.com/pricing (updated manually)
# Format: (from, to, fee_pct, estimated_minutes)
WISE_CORRIDORS: list[tuple] = [
    # Latin America
    ("USD", "MXN",  2.30, 60),
    ("USD", "ARS",  4.20, 60),
    ("USD", "BRL",  2.80, 60),
    ("USD", "COP",  2.60, 60),
    ("USD", "PEN",  2.90, 60),
    # Africa
    ("USD", "NGN",  3.10, 120),
    ("USD", "KES",  3.00, 120),
    ("USD", "GHS",  3.50, 120),
    ("USD", "TZS",  3.20, 120),
    ("USD", "UGX",  3.40, 120),
    # Asia
    ("USD", "PHP",  2.10, 60),
    ("USD", "INR",  1.80, 60),
    ("USD", "BDT",  2.50, 120),
    ("USD", "PKR",  2.80, 120),
    ("USD", "LKR",  2.60, 120),
    ("USD", "NPR",  2.90, 120),
    ("USD", "IDR",  2.20, 60),
    ("USD", "VND",  2.40, 60),
    ("USD", "THB",  2.00, 60),
    # Europe/Fiat
    ("EUR", "USD",  1.90, 60),
    ("GBP", "USD",  1.80, 60),
    ("EUR", "MXN",  2.50, 60),
    ("EUR", "PHP",  2.30, 60),
    ("EUR", "INR",  2.00, 60),
    ("SGD", "PHP",  1.90, 60),
    ("SGD", "INR",  1.80, 60),
    ("SGD", "BDT",  2.30, 120),
    ("AUD", "PHP",  2.20, 60),
    ("AUD", "INR",  2.00, 60),
    ("CAD", "PHP",  2.30, 60),
    ("MXN", "USD",  2.80, 60),
    ("MXN", "EUR",  3.00, 60),
    ("BRL", "USD",  3.20, 60),
    ("COP", "USD",  3.00, 60),
    ("INR", "USD",  2.20, 60),
    ("PHP", "USD",  2.50, 60),
    ("NGN", "USD",  4.00, 120),
    ("KES", "USD",  3.50, 120),
    # Reverse corridors — sending FROM developing countries
    ("INR", "GBP",  2.80, 60),
    ("INR", "EUR",  2.80, 60),
    ("INR", "AUD",  2.80, 60),
    ("PHP", "GBP",  2.80, 60),
    ("PHP", "AUD",  2.80, 60),
    ("NGN", "GBP",  3.50, 120),
    ("KES", "GBP",  3.00, 120),
    ("TRY", "EUR",  2.50, 60),
    ("TRY", "GBP",  2.50, 60),
    ("IDR", "USD",  3.00, 60),
    ("VND", "USD",  3.00, 60),
    ("THB", "USD",  2.50, 60),
    ("BDT", "USD",  3.50, 120),
    ("PKR", "USD",  3.50, 120),
    ("ARS", "EUR",  4.50, 60),
    ("COP", "EUR",  3.00, 60),
    ("ZAR", "GBP",  2.80, 60),
    ("ZAR", "EUR",  2.80, 60),
]

# Western Union / MoneyGram — approximate fees for comparison baseline
TRADITIONAL_CORRIDORS: list[tuple] = [
    # (from, to, service, fee_pct, minutes)
    ("USD", "MXN",  "Western Union", 5.50, 10),
    ("USD", "MXN",  "MoneyGram",     5.20, 10),
    ("USD", "NGN",  "Western Union", 6.80, 30),
    ("USD", "PHP",  "Western Union", 4.80, 10),
    ("USD", "PHP",  "MoneyGram",     4.50, 10),
    ("USD", "INR",  "Western Union", 4.50, 10),
    ("USD", "IDR",  "Western Union", 5.00, 30),
    ("USD", "VND",  "Western Union", 5.20, 30),
    ("USD", "BDT",  "Western Union", 5.50, 30),
    ("USD", "PKR",  "Western Union", 5.80, 30),
    ("USD", "ARS",  "Western Union", 7.20, 30),
    ("USD", "BRL",  "Western Union", 5.80, 30),
]

async def get_wise_edges() -> list[Edge]:
    """Wise corridors as estimates; a corridor without a base rate is left out."""
    rates = await base_rates.usd_rates()
    edges = []
    for from_, to_, fee, minutes in WISE_CORRIDORS:
        rate = base_rates.cross(rates, from_, to_)
        if rate is None:
            continue
        edges.append(Edge(
            from_currency=from_,
            to_currency=to_,
            via="Wise",
            fee_pct=fee,
            estimated_minutes=minutes,
            instructions=f"Send {from_} via Wise -- recipient gets {to_} in ~{max(1, minutes//60)}h "
                         "(estimate, not live: published fee on a daily reference rate)",
            exchange_rate=rate,
        ))
    return edges


async def get_traditional_edges() -> list[Edge]:
    """Return traditional remittance edges as comparison baseline."""
    edges = []
    rates = await base_rates.usd_rates()

    for from_, to_, service, fee, minutes in TRADITIONAL_CORRIDORS:
        rate = base_rates.cross(rates, from_, to_)
        if rate is None:
            continue
        edges.append(Edge(
            from_currency=from_,
            to_currency=to_,
            via=service,
            fee_pct=fee,
            estimated_minutes=minutes,
            instructions=f"Send via {service} -- fees approx {fee}% of amount",
            exchange_rate=rate,
        ))
    return edges
