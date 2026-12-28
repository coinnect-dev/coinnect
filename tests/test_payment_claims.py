"""No payment rail is live, so nothing public may say that one is."""
import json

from fastapi.testclient import TestClient

from coinnect.main import app

client = TestClient(app)


def test_agent_card_offers_no_way_to_pay():
    card = client.get("/.well-known/agent-card.json").json()
    assert card["payment"]["status"] == "not_charging" and card["payment"]["endpoints"] == []
    assert "price_usd" not in json.dumps(card) and "/v1/quote accepts" not in json.dumps(card)


def test_pages_do_not_offer_or_claim_payments():
    assert "cta_x402" not in client.get("/whitepaper").text
    home = client.get("/").text
    assert "MPP" not in home and "x402" not in home


def test_payment_route_for_coinnect_is_the_free_tier():
    r = client.get("/v1/payment-route?amount=0.0001").json()
    assert r["recommended"]["protocol"] == "free_tier" and r["recommended"]["total_cost"] == 0 and r["alternatives"] == []


def test_payment_route_still_answers_for_an_api_that_takes_mpp():
    r = client.get("/v1/payment-route?amount=0.0001&recipient_accepts=mpp,free_tier").json()
    assert r["recommended"]["protocol"] == "mpp"
