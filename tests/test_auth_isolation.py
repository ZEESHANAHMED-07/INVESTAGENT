"""Auth and per-user isolation tests. No Postgres or network: SQLite repository + fake embedder."""
from types import SimpleNamespace
import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import current_user, hash_api_key
from app.config import settings
from app.db.connection import create_pool, get_repository
from app.db.migrate import apply_migrations
from app.db.repository import (
    HistoryRecord,
    PostgresRepository,
    SqliteRepository,
    extract_report_summary,
)
from app.graph.doc_summary import (
    BEGIN_HISTORY_DELIM,
    BEGIN_PREFS_DELIM,
    END_HISTORY_DELIM,
    END_PREFS_DELIM,
    build_planner_prompt,
    build_reporter_prompt,
    format_history_context,
)
from app.main import app
from app.mcp_server import server as mcp_server
from app.rag.chunking import Chunk
from app.rag.service import RagService, get_rag_service
from app.rag.store import DocumentRecord, LEGACY_OWNER_ID, LocalVectorStore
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


def test_preference_validation_and_put_endpoint(ctx):
    ok = ctx.client.put(
        "/me/preferences",
        json={"report_detail": "detailed", "preferred_sources": ["documents", "technical_indicators"]},
        headers=h(KEY_A),
    )
    assert ok.status_code == 200
    assert ok.json()["report_detail"] == "detailed"
    assert ok.json()["preferred_sources"] == ["documents", "technical_indicators"]

    # Unknown key -> 422
    bad_key = ctx.client.put("/me/preferences", json={"unknown_key": 1}, headers=h(KEY_A))
    assert bad_key.status_code == 422

    # Invalid value -> 422
    bad_val = ctx.client.put("/me/preferences", json={"report_detail": "encyclopedic"}, headers=h(KEY_A))
    assert bad_val.status_code == 422


def test_history_isolation_pagination_and_research_thread_id(ctx, monkeypatch):
    from app import main as main_mod

    fake_result = {
        "plan": {"company": "Infosys", "ticker": "INFY.NS", "tasks": ["Check trend"], "data_needed": ["technical_indicators"]},
        "findings": {"technical_indicators": "[TOOL DATA] ok"},
        "completed": ["technical_indicators"],
        "document_ids": [],
        "report": "## Summary\nInfosys historical trend summary.\n\n## Key Points\nDetails.",
    }
    monkeypatch.setattr(main_mod.graph, "invoke", lambda state: fake_result)

    r = ctx.client.post("/research", json={"query": "Check Infosys trend"}, headers=h(KEY_A))
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["thread_id"], str) and len(body["thread_id"]) > 0

    alice_hist = ctx.client.get("/me/history", headers=h(KEY_A))
    assert alice_hist.status_code == 200
    assert alice_hist.json()["total"] == 1
    hist_id = alice_hist.json()["items"][0]["id"]
    assert alice_hist.json()["items"][0]["report_summary"] == "Infosys historical trend summary."

    # Bob sees empty history and cannot delete Alice's history entry (404)
    bob_hist = ctx.client.get("/me/history", headers=h(KEY_B))
    assert bob_hist.status_code == 200 and bob_hist.json()["items"] == []
    assert ctx.client.delete(f"/me/history/{hist_id}", headers=h(KEY_B)).status_code == 404

    # Alice can delete her own history entry
    assert ctx.client.delete(f"/me/history/{hist_id}", headers=h(KEY_A)).status_code == 200


def test_extract_report_summary_derivation():
    report = "# Title\n\n## Summary\nRevenue rose 12%.\n\n## Key Points\nOther text."
    assert extract_report_summary(report) == "Revenue rose 12%."

    no_heading = "A" * 2000
    assert len(extract_report_summary(no_heading)) == 1500


def test_relevant_history_context_delimited_and_capped_at_3(tmp_path):
    repo = SqliteRepository(str(tmp_path / "hist.sqlite"))
    u1 = repo.create_user("u1", hash_api_key("k1"))
    u2 = repo.create_user("u2", hash_api_key("k2"))

    for i in range(5):
        repo.add_history(
            HistoryRecord(
                id=f"h{i}",
                user_id=u1.id,
                thread_id=f"t{i}",
                query=f"Infosys query {i}",
                company="Infosys",
                ticker="INFY.NS",
                sources_used=["technical_indicators"],
                report_summary=f"Summary {i}",
                document_ids=[],
                created_at=f"2026-12-0{i + 1}T00:00:00+00:00",
            )
        )
    repo.add_history(
        HistoryRecord(
            id="other",
            user_id=u2.id,
            thread_id="to",
            query="Infosys secret",
            company="Infosys",
            ticker="INFY.NS",
            sources_used=[],
            report_summary="Other user summary",
            document_ids=[],
            created_at="2026-12-09T00:00:00+00:00",
        )
    )

    relevant = repo.find_relevant_history(u1.id, company="Infosys", ticker="INFY.NS", limit=5)
    # Repository returns up to limit, and format_history_context caps at 3
    formatted = format_history_context(relevant)
    assert "previous research by this user (may be outdated" in formatted
    assert BEGIN_HISTORY_DELIM in formatted and END_HISTORY_DELIM in formatted
    assert "Summary 4" in formatted and "Summary 3" in formatted and "Summary 2" in formatted
    assert "Summary 1" not in formatted
    assert "Other user summary" not in formatted

    prefs = {"report_detail": "brief", "default_currency": "INR"}
    planner_p = build_planner_prompt("Check Infosys", preferences=prefs, history_context=relevant)
    reporter_p = build_reporter_prompt("Infosys", {"documents": "NOT AVAILABLE"}, preferences=prefs, history_context=relevant)
    for p in (planner_p, reporter_p):
        assert BEGIN_PREFS_DELIM in p and END_PREFS_DELIM in p
        assert BEGIN_HISTORY_DELIM in p and END_HISTORY_DELIM in p


def test_migration_runner_ordering_and_idempotency(tmp_path):
    import sqlite3

    mig_dir = tmp_path / "migs"
    mig_dir.mkdir()
    (mig_dir / "002_second.sql").write_text("CREATE TABLE t2 (id INTEGER PRIMARY KEY);", encoding="utf-8")
    (mig_dir / "001_first.sql").write_text("CREATE TABLE t1 (id INTEGER PRIMARY KEY);", encoding="utf-8")

    conn = sqlite3.connect(":memory:")
    first_run = apply_migrations(conn, mig_dir)
    assert first_run == ["001_first.sql", "002_second.sql"]
    assert apply_migrations(conn, mig_dir) == []
    applied = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert applied == ["001_first.sql", "002_second.sql"]
    conn.close()


def test_legacy_rag_documents_isolated_from_normal_users():
    store = LocalVectorStore(":memory:")
    legacy_doc = DocumentRecord("leg1", "old.pdf", "2026-12-01T00:00:00+00:00", 1, 1)
    assert legacy_doc.user_id == LEGACY_OWNER_ID
    store.add_chunks(legacy_doc, [Chunk("leg1", 1, 0, "revenue growth")], [[1.0, 0.0]])

    assert store.list_documents("alice") == []
    assert store.search([1.0, 0.0], top_k=5, user_id="alice") == []
    assert len(store.list_legacy_documents()) == 1


@pytest.mark.integration
@pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL not set")
def test_postgres_repository_roundtrip():
    pool = create_pool(settings.database_url, min_size=1, max_size=2)
    try:
        repo = PostgresRepository(pool)
        uname = f"it_{uuid.uuid4().hex[:8]}"
        user = repo.create_user(uname, hash_api_key(f"k_{uname}"))
        prefs = repo.set_preferences(
            user.id,
            {
                "report_detail": "brief",
                "risk_disclaimer_level": "extended",
                "default_currency": "USD",
                "preferred_sources": ["documents", "technical_indicators"],
            },
        )
        assert prefs["report_detail"] == "brief"
        assert prefs["risk_disclaimer_level"] == "extended"
        assert prefs["default_currency"] == "USD"
        assert prefs["preferred_sources"] == ["documents", "technical_indicators"]

        fetched = repo.get_preferences(user.id)
        assert fetched == prefs
    finally:
        pool.close()