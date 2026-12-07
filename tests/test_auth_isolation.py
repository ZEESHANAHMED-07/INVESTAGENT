"""Auth and per-user isolation tests. No Postgres or network: SQLite repository + fake embedder."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.auth import current_user, hash_api_key
from app.db.connection import get_repository
from app.db.repository import SqliteRepository
from app.main import app
from app.mcp_server import server as mcp_server
from app.rag.service import RagService, get_rag_service
from app.rag.store import LocalVectorStore
from tests.test_rag import FakeEmbedder, _make_pdf

KEY_A = "ia_test_key_alice_000000000000000000"
KEY_B = "ia_test_key_bob_00000000000000000000"
KEY_DISABLED = "ia_test_key_disabled_0000000000000"
DOC_TEXT = "Revenue growth was 15 percent."


def h(key):
    return {"X-API-Key": key}


def _service():
    return RagService(store=LocalVectorStore(":memory:"), embedder=FakeEmbedder(), min_similarity=0.35)


@pytest.fixture
def ctx(tmp_path):
    # Another test may have faked the auth dependency; make sure the real one is active here.
    app.dependency_overrides.pop(current_user, None)
    repo = SqliteRepository(str(tmp_path / "users.sqlite"))
    alice = repo.create_user("alice", hash_api_key(KEY_A))
    bob = repo.create_user("bob", hash_api_key(KEY_B))
    repo.create_user("disabled-user", hash_api_key(KEY_DISABLED), disabled=True)
    service = _service()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_rag_service] = lambda: service
    yield SimpleNamespace(client=TestClient(app), repo=repo, service=service, alice=alice, bob=bob)
    app.dependency_overrides.pop(get_repository, None)
    app.dependency_overrides.pop(get_rag_service, None)


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/documents", None),
        ("POST", "/documents/search", {"query": "revenue growth"}),
        ("GET", "/me/preferences", None),
        ("GET", "/me/history", None),
        ("POST", "/research", {"query": "Analyse Infosys"}),
    ],
)
def test_missing_key_is_401(ctx, method, path, body):
    assert ctx.client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize("key", ["ia_not_a_real_key", KEY_DISABLED])
def test_invalid_or_disabled_key_is_401(ctx, key):
    assert ctx.client.get("/documents", headers=h(key)).status_code == 401


def test_health_is_public(ctx):
    assert ctx.client.get("/health").status_code == 200


def test_user_b_cannot_see_search_or_delete_user_a_document(ctx):
    up = ctx.client.post(
        "/documents",
        files={"file": ("alice.pdf", _make_pdf([DOC_TEXT]), "application/pdf")},
        headers=h(KEY_A),
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Bob sees nothing
    assert ctx.client.get("/documents", headers=h(KEY_B)).json()["documents"] == []
    r = ctx.client.post("/documents/search", json={"query": "revenue growth", "top_k": 5}, headers=h(KEY_B))
    assert r.status_code == 200 and r.json()["results"] == []

    # Bob cannot target Alice's document id
    r = ctx.client.post(
        "/documents/search",
        json={"query": "revenue growth", "document_id": doc_id},
        headers=h(KEY_B),
    )
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert r.json()["results"] == []

    # Bob cannot delete it: not found, no existence leak
    assert ctx.client.delete(f"/documents/{doc_id}", headers=h(KEY_B)).status_code == 404

    # Alice still has it and can search it
    assert doc_id in ctx.client.get("/documents", headers=h(KEY_A)).text
    r = ctx.client.post("/documents/search", json={"query": "revenue growth", "top_k": 5}, headers=h(KEY_A))
    assert len(r.json()["results"]) >= 1

    # Only Alice can delete it
    assert ctx.client.delete(f"/documents/{doc_id}", headers=h(KEY_A)).status_code == 200


def test_preferences_are_separate_per_user(ctx):
    ctx.repo.set_preferences(ctx.alice.id, {"report_detail": "detailed"})
    a = ctx.client.get("/me/preferences", headers=h(KEY_A))
    b = ctx.client.get("/me/preferences", headers=h(KEY_B))
    assert a.status_code == 200 and b.status_code == 200
    assert "detailed" in a.text
    assert "detailed" not in b.text


def test_mcp_search_tool_is_user_scoped(monkeypatch):
    service = _service()
    service.ingest_pdf(_make_pdf([DOC_TEXT]), "report.pdf", user_id="user-alice")
    monkeypatch.setattr(mcp_server, "get_rag_service", lambda: service)

    own = mcp_server.search_financial_documents("revenue growth", user_id="user-alice", top_k=3)
    assert own["result_count"] == 1

    other = mcp_server.search_financial_documents("revenue growth", user_id="user-bob", top_k=3)
    assert other["result_count"] == 0

    with pytest.raises(ValueError):
        mcp_server.search_financial_documents("revenue growth", user_id="../bad", top_k=3)