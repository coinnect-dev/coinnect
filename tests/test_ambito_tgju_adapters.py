"""Parse saved real samples of the Ambito informal dollar feed."""

from coinnect.exchanges.direct_api_adapter import _parse_ambito_informal

# Real response captured from mercados.ambito.com/dolar/informal/variacion on 2026-12-21.
AMBITO = {"compra": "1695,00", "venta": "1705,00", "fecha": "21/12/2026 - 18:55",
          "variacion": "0,89%", "class-variacion": "up", "valor_cierre_ant": "1690,00"}

def test_ambito_informal_midpoint():
    (e,) = _parse_ambito_informal(AMBITO)
    assert (e.from_currency, e.to_currency) == ("USD", "ARS")
    assert e.exchange_rate == 1700.0
