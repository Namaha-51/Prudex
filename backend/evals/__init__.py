"""Grounding evals: a golden brief set and checks that board output rests on real, retrieved evidence.

    dataset.py    load and validate evals/eval_dataset.json
    corpus.py     the company corpus as an id index (knowledge_base/companies*.json)
    citations.py  deterministic checks: every cited company id exists and matches the corpus
    judge.py      model-as-judge: is each objection supported, extrapolated or fabricated
    runner.py     runs one brief through the same path as /api/generate-graph and scores it
"""
