# InvestAgent Security & Trust Boundary

## 1. End-User Authentication & Key Handling
- End users authenticate to the FastAPI API (`app/main.py`) via the `X-API-Key` header.
- `scripts/create_user.py` generates a high-entropy random token (`ia_...`), prints it once, and stores only its SHA-256 hex digest in `users.api_key_hash`.
- `app/auth.py` hashes the incoming header and verifies it with constant-time comparison (`hmac.compare_digest`), rejecting missing, unknown, or disabled keys with `401 Unauthorized` and metadata-only warnings (keys and hashes are never logged).
- `GET /health` is the only unauthenticated endpoint.

## 2. Application-Level Per-User Isolation
- InvestAgent connects to PostgreSQL using a server role (`DATABASE_URL`). Rather than relying on database RLS alone, every repository method (`app/db/repository.py`) and vector-store method (`app/rag/store.py`) requires `user_id` and scopes every `SELECT`, `INSERT`, and `DELETE` by `user_id`.
- Attempting to list, search, or delete another user's document or history entry behaves identically to a missing ID (`404 Not Found`), preventing cross-tenant existence leaks.
- Pre-auth documents migrated in SQLite are assigned `user_id = '__legacy__'`, which API and MCP search paths explicitly reject.

## 3. API ↔ MCP Server Trust Boundary
- The MCP server (`app/mcp_server/server.py`, port `8001`) is an internal backend service **not exposed to end users**.
- It authenticates callers using the shared service bearer key (`Authorization: Bearer <MCP_API_KEY>`) via `BearerAuthMiddleware`.
- Because end users never call the MCP server directly, the MCP server trusts the InvestAgent API (after `current_user` verification) to forward the authenticated caller's `user_id` inside graph state (`worker_documents` -> `search_financial_documents(query, user_id, ...)`), and enforces `user_id` scoping inside `RagService` and `LocalVectorStore`.

## 4. Prompt-Injection & Data Boundaries
- User preferences are restricted to an allowlist of keys and enum/subset values (`422` on invalid input) and serialized inside `<<<BEGIN_USER_PREFERENCES>>>` delimiters.
- Past research context is capped at 3 runs for the same user, enclosed in `<<<BEGIN_PREVIOUS_RESEARCH_CONTEXT>>>`, and marked as potentially outdated (never live evidence).
- Retrieved PDF text is enclosed in `<<<BEGIN_UNTRUSTED_DOCUMENT_TEXT>>>` delimiters with spoofed markers neutralized.
