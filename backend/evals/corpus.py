"""The company corpus as {id: record}, read straight from knowledge_base (no vector store needed)."""
from __future__ import annotations

from functools import lru_cache
import json

from engines.case_engine import KNOWLEDGE_DIR


@lru_cache(maxsize=1)
def corpus_index() -> dict[str, dict]:
    index: dict[str, dict] = {}
    for path in sorted(KNOWLEDGE_DIR.glob("companies*.json")):
        for record in json.loads(path.read_text(encoding="utf-8")):
            index.setdefault(record["id"], record)
    return index
