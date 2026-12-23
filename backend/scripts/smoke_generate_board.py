"""Smoke test: generate one board from the API and check the fields the page reads.

Run from backend/ with the backend already started on port 8000:
    .venv\\Scripts\\python.exe scripts\\smoke_generate_board.py

It exits 0 only when the board has the arrays the graph and LeftPanel read
(nodes, edges, market_sentiment.personas, consumer_responses, market_precedents).
"""

import json
import os
import sys

import requests

BASE = os.environ.get("PRUDEX_API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("PRUDEX_API_KEY", "")

# Same shape the questionnaire sends (createStructuredBrief in app/page.tsx).
BRIEF = json.dumps({
    "business_simulation": {
        "concept": "A mobile app that helps freelance designers track invoices and get paid faster.",
        "target_user": "Freelance graphic designers with 3 to 10 clients.",
        "core_problem": "Designers chase late payments over email and lose track of who owes them.",
        "expected_price_point": "$12 per month",
        "acquisition_channel": "App Store search and designer communities.",
    }
})


def main() -> int:
    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    response = requests.post(f"{BASE}/api/generate-graph", json={"prompt": BRIEF}, headers=headers, timeout=600)
    if response.status_code != 200:
        print(f"FAIL: HTTP {response.status_code}: {response.text[:400]}")
        return 1
    board = response.json()
    if board.get("needs_input"):
        print("FAIL: the backend asked for clarification; the brief is too generic for this test.")
        return 1

    problems = []
    for key in ("nodes", "edges"):
        if not isinstance(board.get(key), list):
            problems.append(f"{key} is missing or not a list")
    sentiment = board.get("market_sentiment") or {}
    for key in ("personas", "consumer_responses", "market_precedents"):
        if not isinstance(sentiment.get(key), list):
            problems.append(f"market_sentiment.{key} is missing or not a list")

    if problems:
        print("FAIL:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"PASS: {len(board['nodes'])} nodes, {len(board['edges'])} edges, "
          f"{len(sentiment['personas'])} personas, {len(sentiment['market_precedents'])} real-company precedents.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
