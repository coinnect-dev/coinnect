"""Parse saved real samples of the Ambito informal dollar and TGJU USD/IRR feeds."""

from coinnect.exchanges.direct_api_adapter import (
    _parse_ambito_informal,
    _parse_tgju_usd_irr,
)

# Real response captured from mercados.ambito.com/dolar/informal/variacion on 2026-12-21.
AMBITO = {"compra": "1695,00", "venta": "1705,00", "fecha": "21/12/2026 - 18:55",
          "variacion": "0,89%", "class-variacion": "up", "valor_cierre_ant": "1690,00"}

# Trimmed real response from call1.tgju.org/ajax.json on 2026-12-21.
TGJU = {"current": {"price_dollar_rl": {"p": "2,900,900", "h": "2,913,000", "l": "2,880,000",
                                        "ts": "2026-12-21 00:00:00"}}}


def test_ambito_informal_midpoint():
    (e,) = _parse_ambito_informal(AMBITO)
    assert (e.from_currency, e.to_currency) == ("USD", "ARS")
    assert e.exchange_rate == 1700.0


def test_tgju_usd_irr():
    (e,) = _parse_tgju_usd_irr(TGJU)
    assert (e.from_currency, e.to_currency) == ("USD", "IRR")
    assert e.exchange_rate == 2900900.0
