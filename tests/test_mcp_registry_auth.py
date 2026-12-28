from fastapi.testclient import TestClient

from coinnect.main import MCP_REGISTRY_AUTH, app


def test_registry_auth_served():
    r = TestClient(app).get("/.well-known/mcp-registry-auth")
    assert r.status_code == 200
    assert r.text == MCP_REGISTRY_AUTH
    assert r.text.startswith("v=MCPv1; k=ed25519; p=")
    assert len(r.text.rsplit("p=", 1)[1]) == 44  # base64 of a 32-byte ed25519 public key (raw 32 bytes)
