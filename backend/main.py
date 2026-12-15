"""Prudex API entry point: `uvicorn main:app --reload` from backend/.

Layout:
  api/routes.py      HTTP endpoints
  pipeline.py        runs the stages in order with self-healing retries
  stages/            one module per pipeline stage (domain, personas, competitors, board, playbook, chat)
  prompts/           the model prompt for each stage
  core/              config tables, Pydantic schemas, text validators, brief parsing, model client
  engines/           retrieval and scoring engines (cases, competitor pool, domain intent, market scoring, RAG)
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import router
from core.llm_client import describe as describe_llm


app = FastAPI()
print(f"LLM: {describe_llm()}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
