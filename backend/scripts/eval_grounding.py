"""Grounding eval on the 30 golden briefs in evals/eval_dataset.json.

    cd backend
    .venv/bin/python scripts/eval_grounding.py                    # offline: domain accuracy + retrieval recall, no model calls
    .venv/bin/python scripts/eval_grounding.py --llm              # + full boards, phantom-citation check, risk coverage
    .venv/bin/python scripts/eval_grounding.py --llm --judge      # + model-as-judge hallucination rate
    .venv/bin/python scripts/eval_grounding.py --llm --ids dairy_coop qcommerce --concurrency 2

Exit code 1 when domain accuracy is below --min-domain-accuracy, when any board
shows a phantom citation, or (with --max-hallucination) when the judged
hallucination rate is above it. A JSON report goes to eval_reports/.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import nullcontext
from datetime import datetime
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from evals.dataset import DOMAIN_ACCURACY_GATE, load_dataset  # noqa: E402
from evals.runner import evaluate_all, model_stubbed, summarise  # noqa: E402



def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--llm", action="store_true", help="build full boards with the model API")
    parser.add_argument("--judge", action="store_true", help="also run the model-as-judge (needs --llm)")
    parser.add_argument("--ids", nargs="+", help="only these brief ids")
    parser.add_argument("--concurrency", type=int, default=2, help="briefs at once (default 2; the free Groq tier rate-limits)")
    parser.add_argument("--min-domain-accuracy", type=float, default=DOMAIN_ACCURACY_GATE)
    parser.add_argument("--max-hallucination", type=float, default=None, help="fail above this judged rate, e.g. 0.1")
    parser.add_argument("--report", type=Path, default=None, help="report path (default eval_reports/grounding-<time>.json)")
    args = parser.parse_args()
    if args.judge and not args.llm:
        parser.error("--judge needs --llm")

    items = load_dataset(ids=args.ids)
    print(f"{len(items)} briefs, {'model on' if args.llm else 'model stubbed'}, concurrency {args.concurrency}")
    with (nullcontext() if args.llm else model_stubbed()):
        results = asyncio.run(evaluate_all(items, with_board=args.llm, with_judge=args.judge, concurrency=args.concurrency))
    summary = summarise(results)

    report_path = args.report or BACKEND / "eval_reports" / f"grounding-{datetime.now():%Y%m%d-%H%M%S}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"summary": summary, "results": [r.to_dict() for r in results]}, indent=1), encoding="utf-8")

    print("\n" + json.dumps(summary, indent=1))
    print(f"report: {report_path}")
    failures = []
    if summary["domain_accuracy"] is not None and summary["domain_accuracy"] < args.min_domain_accuracy:
        failures.append(f"domain accuracy {summary['domain_accuracy']:.2f} < {args.min_domain_accuracy:.2f}")
    if summary["phantom_citations"]:
        failures.append(f"{summary['phantom_citations']} phantom citation(s)")
    if args.max_hallucination is not None and summary["hallucination_rate"] is not None \
            and summary["hallucination_rate"] > args.max_hallucination:
        failures.append(f"hallucination rate {summary['hallucination_rate']:.2f} > {args.max_hallucination:.2f}")
    for failure in failures:
        print(f"FAIL: {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
