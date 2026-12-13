# InvestAgent

Multi-agent AI investment research tool for educational analysis (LangGraph, FastAPI, MCP v2, Gemini, Next.js). **Not financial advice.**

## Architecture

- **Backend (`app/`)**: FastAPI REST API (`POST /research`, `/documents*`, `/me/*`, `/prices/{ticker}`, `GET /health`) + LangGraph supervisor/worker pipeline + local SQLite RAG vector store + PostgreSQL persistence (`users`, `user_preferences`, `research_history`, `daily_usage`).
- **Internal MCP Server (`app/mcp_server/server.py`)**: Runs inside the same container on `127.0.0.1:8001` behind `MCP_API_KEY` bearer auth (`get_historical_prices`, `calculate_technical_indicators`, `search_financial_documents`).
- **Frontend (`frontend/`)**: Next.js (JavaScript) + Tailwind CSS dark dashboard deployed separately (e.g., Vercel).

---

## Environment Variables

> **Never commit `.env` or secret values.** Configure these variable names in your Railway / Vercel dashboards.

### Backend (Railway)
Required:
- `GOOGLE_API_KEY`
- `MCP_API_KEY`
- `DATABASE_URL` (for Supabase Transaction Mode pooler `:6543`, URL-encode special password characters)

Recommended / Configurable:
- `ENVIRONMENT` (`production` disables `/docs`, `/redoc`, and `/openapi.json`)
- `FRONTEND_ORIGIN` (Vercel frontend origin for CORS, e.g. your deployed frontend URL)
- `GEMINI_MODEL`
- `EMBEDDING_MODEL`
- `RAG_DB_PATH` (set to `/data/rag.sqlite` when using the Railway persistent volume)
- `MCP_SERVER_URL` (defaults to `http://127.0.0.1:8001/mcp`)
- `STARTUP_CHECK`
- `LLM_TIMEOUT_SECONDS`
- `LLM_MAX_RETRIES`
- `RAG_MAX_FILE_BYTES`
- `RAG_MAX_PAGES`
- `RAG_MIN_SIMILARITY`
- `RAG_RELATIVE_MARGIN`
- `DB_POOL_MIN_SIZE`
- `DB_POOL_MAX_SIZE`
- `RATE_LIMIT_WINDOW_SECONDS`
- `RATE_LIMIT_RESEARCH_PER_WINDOW`
- `RATE_LIMIT_UPLOAD_PER_WINDOW`
- `RATE_LIMIT_SEARCH_PER_WINDOW`
- `DAILY_RESEARCH_QUOTA`
- `DAILY_UPLOAD_QUOTA`

### Frontend (Vercel)
- `NEXT_PUBLIC_API_URL` (set to your Railway backend public URL without a trailing slash)

---

## Deploying Backend to Railway

1. Create a new Railway service connected to the repository root (`Dockerfile` builds the Python 3.13 slim backend image and launches `./start.sh`).
2. Attach a **Railway Persistent Volume** mounted at `/data` so uploaded PDF embeddings survive container restarts and redeployments.
3. Set `RAG_DB_PATH` to `/data/rag.sqlite` (and all required environment variables listed above, including `ENVIRONMENT=production` and `FRONTEND_ORIGIN`).
4. On container boot, `start.sh` automatically:
   - Ensures the `RAG_DB_PATH` parent directory exists
   - Runs `python -m scripts.migrate` when `DATABASE_URL` is set
   - Starts the internal MCP server on `127.0.0.1:8001`
   - Starts FastAPI (`uvicorn`) on `0.0.0.0:$PORT`
   - Exits immediately if either process dies so Railway can restart cleanly

## Deploying Frontend to Vercel

1. Create a Vercel project with **Root Directory** set to `frontend`.
2. Add the environment variable `NEXT_PUBLIC_API_URL` pointing to your Railway backend URL.
3. Deploy. Copy the resulting Vercel URL into Railway's `FRONTEND_ORIGIN` variable so CORS allows browser requests.

---

## Creating & Revoking Production Users

Run commands inside the deployed Railway environment using the Railway CLI:

```powershell
# Create a user (prints the one-time X-API-Key token; store it securely)
railway run python -m scripts.create_user --name alice

# Revoke a user's API key (subsequent requests return 401)
railway run python -m scripts.disable_user --name alice
```

---

## Local Development

```powershell
# Terminal 1 — MCP server (port 8001)
.\.venv\Scripts\python.exe -m app.mcp_server.server

# Terminal 2 — FastAPI API (port 8000)
.\.venv\Scripts\uvicorn.exe app.main:app --reload

# Terminal 3 — Next.js frontend (port 3000)
cd frontend
npm run dev
```

Run backend tests:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
