"""Offline accuracy check for the domain picker on 240 real startup ideas (no model calls).

Each test idea is a YC company: its one-liner is the concept, the first line of
its description is the problem, and its YC category (mapped to our domains) is
the right answer. Test companies are excluded from the company vote, so the
picker never sees its own answer.

    cd backend && .venv/bin/python scripts/eval_domain.py            # before vs after
    .venv/bin/python scripts/eval_domain.py --sweep                   # gap thresholds on the tune half
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import random
import re
import sys

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from engines import domain_intent as di  # noqa: E402

# Test labels: only categories that clearly belong to one domain (same 240 as the first test).
TEST_LABELS = {
    **{s: "FINTECH" for s in ("Fintech", "Fintech -> Payments", "Fintech -> Consumer Finance", "Fintech -> Credit and Lending",
                              "Fintech -> Insurance", "Fintech -> Banking and Exchange")},
    "Education": "EDTECH",
    "Healthcare -> Healthcare IT": "HEALTHTECH",
    "Healthcare -> Consumer Health and Wellness": "HEALTHTECH",
    "Consumer -> Social": "CONSUMER_SOCIAL",
    **{s: "B2B_SAAS" for s in ("B2B -> Engineering, Product and Design", "B2B -> Productivity", "B2B -> Sales",
                               "B2B -> Finance and Accounting", "B2B -> Human Resources", "B2B -> Legal")},
    "Industrials -> Manufacturing and Robotics": "HARDWARE_CAPEX",
}
PER_DOMAIN = 40


def test_set() -> list[dict]:
    records = json.loads((BACKEND / "knowledge_base" / "companies.json").read_text(encoding="utf-8"))
    random.seed(7)
    by_domain = collections.defaultdict(list)
    for record in records:
        domain = TEST_LABELS.get(record.get("subindustry"))
        if domain and record.get("one_liner") and record.get("description"):
            by_domain[domain].append(record)
    cases = []
    for domain, items in by_domain.items():
        for record in random.sample(items, min(PER_DOMAIN, len(items))):
            problem = re.split(r"(?<=[.!?])\s", record["description"])[0][:300]
            cases.append({"id": record["id"], "truth": domain, "fields": {"concept": record["one_liner"], "core_problem": problem}})
    return cases


def metrics(rows: list[tuple[str, dict]], gap_t: float, top_t: float = 0.0, tiny_t: float = di.TINY_GAP_T) -> dict:
    asked = built = correct = among_options = 0
    for truth, s in rows:
        if s["gap"] < gap_t or s["top"] < top_t:
            asked += 1
            count = 3 if s["gap"] < tiny_t else 2
            among_options += truth in [d for d, _ in s["ranked"][:count]]
        else:
            built += 1
            correct += s["domain"] == truth
    return {"n": len(rows), "asked": asked / len(rows), "acc_built": correct / built if built else 0.0,
            "built": built, "right_option_offered": among_options / asked if asked else 1.0,
            "top1": sum(s["domain"] == t for t, s in rows) / len(rows)}


def show(name: str, m: dict) -> None:
    print(f"{name:34} asked {m['asked']:4.0%} | right when it builds {m['acc_built']:4.0%} ({m['built']}) | "
          f"right answer among options {m['right_option_offered']:4.0%} | top-1 overall {m['top1']:4.0%}")


def buckets(rows):
    for lo, hi in ((0, .02), (.02, .04), (.04, .06), (.06, .08), (.08, 1)):
        part = [(t, s) for t, s in rows if lo <= s["gap"] < hi]
        if part:
            print(f"   gap {lo:.2f}-{hi:.2f}: n={len(part):3} right {sum(s['domain'] == t for t, s in part) / len(part):4.0%}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    cases = test_set()
    exclude = frozenset(case["id"] for case in cases)
    halves = {"tune": cases[0::2], "check": cases[1::2]}

    before = {k: [(c["truth"], di.score(c["fields"], exclude_ids=exclude, sources=[di.curated_source])) for c in v] for k, v in halves.items()}
    after = {k: [(c["truth"], di.score(c["fields"], exclude_ids=exclude)) for c in v] for k, v in halves.items()}

    if args.sweep:
        for g in (0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08):
            show(f"after, tune half, gap<{g}", metrics(after["tune"], g))
        return 0
    for half in ("tune", "check"):
        print(f"--- {half} half ({len(halves[half])} ideas)")
        show("before: examples only, gap 0.04+0.30", metrics(before[half], 0.04, 0.30, tiny_t=-1))
        show(f"after: + company vote, gap {di.GAP_T}", metrics(after[half], di.GAP_T))
    print("--- after, accuracy by gap (both halves)")
    buckets(after["tune"] + after["check"])
    wrong = collections.Counter((t, s["domain"]) for t, s in after["tune"] + after["check"] if s["domain"] != t and s["gap"] >= di.GAP_T)
    print("built but wrong (truth -> picked):", wrong.most_common(6))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
