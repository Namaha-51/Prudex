"""Prudex API entry point: `uvicorn main:app --reload` from backend/.

Layout:
  api/               HTTP routers (analysis, boards, interviews, health) and request guards
  pipeline.py        runs the stages in order with self-healing retries
  stages/            one module per pipeline stage (domain, personas, competitors, board, playbook, chat)
  prompts/           the model prompt for each stage
  core/              settings, config tables, Pydantic schemas, text validators, brief parsing, model client
  engines/           retrieval and scoring engines (cases, competitor pool, domain intent, market scoring, RAG)
  storage/           saved boards (Postgres in production, SQLite locally)
  evals/             grounding checks used by scripts/eval_grounding.py
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.boards import router as boards_router
from api.health import router as health_router
from api.interviews import router as interviews_router
from api.routes import router as analysis_router
from core.llm_client import describe as describe_llm
from core.settings import Settings, load_settings
from storage.boards import BoardRepository
from storage.database import build_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    repository = BoardRepository(build_engine(settings.database_url))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        repository.create_schema()
        print(f"LLM: {describe_llm()}")
        print(f"Prudex API: env={settings.environment}, origins={','.join(settings.allowed_origins)}, "
              f"API key {'required' if settings.api_key else 'NOT required (development only)'}")
        yield
        repository.engine.dispose()

    app = FastAPI(title="Prudex API", lifespan=lifespan)
    app.state.settings = settings
    app.state.boards = repository
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-API-Key", "X-Prudex-Client"],
    )
    app.include_router(health_router)
    app.include_router(analysis_router)
    app.include_router(boards_router)
    app.include_router(interviews_router)
    return app


app = create_app()
