"""
Yellow Card adapter — African crypto-to-fiat exchange.

Yellow Card operates in Nigeria (NGN), Ghana (GHS), Kenya (KES), Uganda (UGX),
Tanzania (TZS), Rwanda (RWF), Cameroon (XAF), and others.

These are estimates: a static fee on top of the daily base rate (coinnect.base_rates).

Yellow Card API docs: https://developers.yellowcard.io
"""

import logging

from coinnect import base_rates
from coinnect.routing.engine import Edge

logger = logging.getLogger(__name__)

# Yellow Card supports USDC and USDT as the bridge currency into local fiat.
# Fee structure: 0.5–1.0% depending on corridor and volume.
# Times: mobile money / bank deposits typically 5–30 minutes in practice.
YELLOWCARD_CORRIDORS: list[tuple] = [
    # (from_currency, to_currency, fee_pct, estimated_minutes)
    ("USDC", "NGN", 0.75, 20),   # Nigeria — largest corridor
    ("USDC", "GHS", 0.80, 20),   # Ghana
    ("USDC", "KES", 0.75, 20),   # Kenya (M-Pesa / bank)
    ("USDC", "UGX", 0.90, 30),   # Uganda (MTN Mobile Money)
    ("USDC", "TZS", 0.90, 30),   # Tanzania
    ("USDC", "ZAR", 0.70, 30),   # South Africa
    ("USDC", "XAF", 1.00, 60),   # Cameroon / Central Africa CFA
    ("USDC", "RWF", 0.90, 30),   # Rwanda
    ("USDT", "NGN", 0.75, 20),
    ("USDT", "GHS", 0.80, 20),
    ("USDT", "KES", 0.75, 20),
]

async def get_yellowcard_edges() -> list[Edge]:
    """Return Yellow Card conversion edges for African fiat corridors."""
    edges = []
    rates = await base_rates.usd_rates()

    for from_, to_, fee, minutes in YELLOWCARD_CORRIDORS:
        rate = base_rates.cross(rates, from_, to_)
        if rate is None:
            continue  # no base rate: no price, never a made-up one
        region = _region(to_)
        edges.append(Edge(
            from_currency=from_,
            to_currency=to_,
            via="Yellow Card",
            fee_pct=fee,
            estimated_minutes=minutes,
            instructions=f"Send {from_} to {to_} via Yellow Card — {region} delivery in ~{minutes}m",
            exchange_rate=rate,
        ))

    return edges


def _region(currency: str) -> str:
    return {
        "NGN": "Nigeria (bank or mobile money)",
        "GHS": "Ghana (mobile money or bank)",
        "KES": "Kenya (M-Pesa or bank)",
        "UGX": "Uganda (MTN Mobile Money)",
        "TZS": "Tanzania (mobile money)",
        "ZAR": "South Africa (bank transfer)",
        "XAF": "Cameroon/Central Africa (mobile money)",
        "RWF": "Rwanda (mobile money)",
    }.get(currency, "African corridor")
