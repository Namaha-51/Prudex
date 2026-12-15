"""Build the vector indexes in .prudex_chroma ahead of time (the Docker image runs this at build).

Without this, the first request after a deploy embeds ~23k companies and the
knowledge base (about 2 minutes per 6,000 companies on CPU) before it can answer.

    cd backend && .venv/bin/python scripts/build_index.py
"""
from __future__ import annotations

from pathlib import Path
import sys
import time

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def main() -> int:
    from engines.case_engine import CaseEngine
    from engines.rag_engine import LocalRAGEngine

    started = time.time()
    cases = CaseEngine()
    if cases.collection is None:
        print("chromadb is not installed; nothing to index.")
        return 1
    print(f"company index: {cases.collection.count()} records")
    LocalRAGEngine()
    print(f"indexes ready in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
