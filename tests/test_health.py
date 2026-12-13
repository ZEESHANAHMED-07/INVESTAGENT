from fastapi.testclient import TestClient
from app.main import app, create_fastapi_app


def test_health():
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "no-referrer"


def test_production_disables_docs_and_openapi():
    prod_app = create_fastapi_app("production")
    client = TestClient(prod_app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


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