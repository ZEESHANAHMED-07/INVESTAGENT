from fastapi.testclient import TestClient
from app.main import app


def test_health():
    r = TestClient(app).get("/health")
    assert r.status_code == 200


def test_cors_allows_configured_origin_and_exposes_retry_after():
    client = TestClient(app)
    ok = client.options(
        "/research",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-API-Key",
        },
    )
    assert ok.status_code == 200
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"

    get_ok = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert get_ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "Retry-After" in (get_ok.headers.get("access-control-expose-headers") or "")

    denied = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in denied.headers