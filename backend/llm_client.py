"""One place for every model call: any OpenAI-compatible chat API, with the user's own key.

Settings come from the environment or backend/.env (real environment variables win):
PRUDEX_LLM_BASE_URL, PRUDEX_LLM_API_KEY, PRUDEX_MODEL.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import time

import requests

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 4
MAX_RETRY_WAIT = 30.0


def load_env(path: Path = Path(__file__).resolve().parent / ".env") -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env()


def _settings() -> tuple[str, str, str]:
    return (
        (os.environ.get("PRUDEX_LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/"),
        os.environ.get("PRUDEX_MODEL") or DEFAULT_MODEL,
        os.environ.get("PRUDEX_LLM_API_KEY", ""),
    )


def describe() -> str:
    base, model, key = _settings()
    return f"{model} at {base}, API key {'set' if key else 'MISSING (set PRUDEX_LLM_API_KEY in backend/.env)'}"


def _retry_wait(response: requests.Response, attempt: int) -> float:
    try:
        wait = float(response.headers.get("Retry-After", ""))
    except ValueError:
        wait = 2.0 ** (attempt + 1)
    return min(max(wait, 0.0), MAX_RETRY_WAIT)


def _chat(prompt: str, *, max_tokens: int, temperature: float, timeout, json_mode: bool) -> str:
    base, model, key = _settings()
    if not key:
        raise ValueError("PRUDEX_LLM_API_KEY is not set.")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    attempt = 0
    while True:
        response = requests.post(
            f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=timeout
        )
        # Some providers reject JSON mode, or fail it on output they cannot parse.
        if response.status_code == 400 and body.pop("response_format", None):
            continue
        if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
            time.sleep(_retry_wait(response, attempt))
            attempt += 1
            continue
        response.raise_for_status()
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError("The model API returned no message.") from error
        return re.sub(r"<think>.*?</think>", "", content or "", flags=re.DOTALL).strip()


def llm_json(prompt: str, *, max_tokens: int, temperature: float, timeout=(5, 120)) -> str:
    """Raw reply text of a JSON-mode call; the caller parses and validates it."""
    return _chat(prompt, max_tokens=max_tokens, temperature=temperature, timeout=timeout, json_mode=True)


def llm_text(prompt: str, *, max_tokens: int, temperature: float, timeout=(5, 60)) -> str:
    return _chat(prompt, max_tokens=max_tokens, temperature=temperature, timeout=timeout, json_mode=False)
