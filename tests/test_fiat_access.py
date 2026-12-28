"""Tests for fiat_leg_allowed."""

import pytest
from coinnect.routing.fiat_access import fiat_leg_allowed


@pytest.mark.parametrize("ex", ["mexc", "binance", "Mexc", "BINANCE"])
def test_usd_us_denied(ex):
    assert fiat_leg_allowed(ex, "USD", "US") is False


@pytest.mark.parametrize("ex", ["kraken", "coinbase", "bitstamp", "gemini", "uphold", "Kraken"])
def test_usd_us_allowed(ex):
    assert fiat_leg_allowed(ex, "USD", "US") is True


def test_unknown_corridor_allowed():
    assert fiat_leg_allowed("mexc", "MXN", "MX") is True
    assert fiat_leg_allowed("mexc", "USD", "BR") is True
    assert fiat_leg_allowed("someexchange", "USD", "US") is True
