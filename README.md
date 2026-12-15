# Prudex

Prudex turns a startup brief into a decision board: buyer personas, friction branches, real lookalike companies, competitors and a founder playbook.

- `app/`, `components/`, `lib/`: the Next.js frontend. The browser calls `/api/prudex/*`, a server-side proxy (`app/api/prudex/[...path]/route.ts`) that forwards to the backend with the API key.
- `backend/`: the FastAPI backend (see the module map at the top of `backend/main.py`).

## Run locally

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env    # paste PRUDEX_LLM_API_KEY; the deployment settings can stay empty
.venv/bin/uvicorn main:app --reload
```

```bash
npm install && npm run dev    # http://localhost:3000
```

With no settings, the backend allows calls without an API key, saves boards to `backend/data/prudex.db` (SQLite) and allows CORS from `localhost:3000` and `3001`. The first request builds the vector indexes in `backend/.prudex_chroma` (several minutes on CPU, about 2 minutes per 6,000 companies). Run `backend/scripts/build_index.py` to do that ahead of time.

## Configuration

| Where | Setting | Purpose |
| --- | --- | --- |
| `backend/.env` | `PRUDEX_LLM_BASE_URL`, `PRUDEX_MODEL`, `PRUDEX_LLM_API_KEY` | Model provider (OpenAI-compatible) |
| `backend/.env` | `PRUDEX_ENV` | `production` makes the key and database required at startup |
| `backend/.env` | `PRUDEX_API_KEY` | Shared secret on every model and board route (`X-API-Key`) |
| `backend/.env` | `ALLOWED_ORIGINS` | Comma-separated CORS origins |
| `backend/.env` | `DATABASE_URL` | Postgres URL for saved boards (SQLite when empty) |
| `.env.local` | `PRUDEX_API_URL` | Where the frontend's proxy finds the backend |
| `.env.local` | `PRUDEX_API_KEY` | Same value as the backend's; stays on the Next.js server |

## Deploy

- Backend: `docker build -t prudex-api backend/`. The image bakes the vector indexes into a cached layer, runs as a non-root user and serves `/health` (liveness) and `/health/ready` (database check). Set `PRUDEX_ENV=production`, `PRUDEX_API_KEY`, `DATABASE_URL` (managed Postgres) and the model settings.
- Frontend: any Next.js host. Set `PRUDEX_API_URL` and `PRUDEX_API_KEY` on the server.
- `docker compose up --build` runs the backend with a local Postgres for a production-like check.

Saved boards belong to an anonymous id kept in the browser's localStorage. There are no user accounts yet, so a board cannot follow a person to another device.

## Checks

```bash
cd backend
.venv/bin/python -m pytest -q tests                        # unit and API tests
.venv/bin/python scripts/stage_check.py domain --strict    # domain picker on the 30 golden briefs
.venv/bin/python scripts/stage_check.py competitor --strict  # no phantom company citations
.venv/bin/python scripts/eval_grounding.py                 # offline grounding eval
.venv/bin/python scripts/eval_grounding.py --llm --judge   # full boards + hallucination rate (uses the model API)
```

The golden briefs are in `backend/evals/eval_dataset.json`: 10 proven patterns, 10 failed or tarpit patterns and 10 ambiguous cases, each with its acceptable domains, real reference companies and expected risks.
