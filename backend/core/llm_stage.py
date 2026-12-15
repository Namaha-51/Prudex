"""The single model call every stage goes through (stage_check stubs this function)."""
import json

import requests

from core.llm_client import llm_json
from core.validators import parse_llm_json


def stage_model_json(stage: str, prompt: str, *, num_predict: int, temperature: float, read_timeout: float = 120) -> dict | None:
    """Run one isolated model stage; stage callers own deterministic recovery.

    """
    try:
        reply_text = llm_json(prompt, max_tokens=num_predict, temperature=temperature, timeout=(5, read_timeout))
        return parse_llm_json(reply_text)
    except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
        print(f"{stage} stage recovery used: {error}")
        return None
