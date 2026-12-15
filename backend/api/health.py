"""Liveness and readiness probes. No model calls, no auth: safe for load balancers."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/")
def read_root() -> dict:
    return {"status": "Prudex API is active"}


@router.get("/health")
def health() -> dict:
    """The process is up."""
    return {"status": "ok"}


@router.get("/health/ready")
def ready(request: Request):
    """The process can serve: the board database answers."""
    database_ok = request.app.state.boards.ping()
    body = {"status": "ok" if database_ok else "degraded", "database": "ok" if database_ok else "unreachable"}
    return JSONResponse(body, status_code=200 if database_ok else 503)
