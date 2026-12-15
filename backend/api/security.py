"""Request guards shared by the routers."""
from __future__ import annotations

import hmac
import re

from fastapi import Header, HTTPException, Request

CLIENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{16,64}$")


def verify_api_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    """Every route that spends model quota or touches saved boards needs the shared key.

    With no PRUDEX_API_KEY configured (local development only; production refuses
    to start without one) the check is skipped.
    """
    expected = request.app.state.settings.api_key
    if not expected:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or invalid API key.")


def client_id(x_prudex_client: str | None = Header(default=None)) -> str:
    """The anonymous browser id that owns saved boards (until real user accounts exist)."""
    if not x_prudex_client or not CLIENT_ID_PATTERN.fullmatch(x_prudex_client):
        raise HTTPException(status_code=400, detail="Missing or malformed X-Prudex-Client header.")
    return x_prudex_client
