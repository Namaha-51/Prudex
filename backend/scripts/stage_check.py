"""Run one pipeline stage on saved test briefs and print a short pass/fail table.

Cheaper than a full board: a stage takes seconds offline, longer with the model API.

    cd backend
    .venv/bin/python scripts/stage_check.py scores            # offline, instant
    .venv/bin/python scripts/stage_check.py domain --llm      # stage 0 with model
    .venv/bin/python scripts/stage_check.py competitor --llm --brief dairy
    .venv/bin/python scripts/stage_check.py unclear
    .venv/bin/python scripts/stage_check.py domain --strict       # golden set: fail below the accuracy gate
    .venv/bin/python scripts/stage_check.py competitor --strict   # golden set: fail on any phantom citation

Without --llm every model call is stubbed out, so only deterministic code runs.
--strict runs the stage on the 30 briefs in evals/eval_dataset.json instead of
the saved briefs below and exits 1 on a regression.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

BRIEFS: dict[str, dict] = {
    "dairy": dict(
        concept="Mobile app for a dairy cooperative to record milk collection, fat percentage and farmer payments",
        target_user="Village milk collection centres and dairy farmers in Anand, Gujarat",
        core_problem="Milk quantity and fat are written in paper registers, payments to farmers are late and disputes are common",
        expected_price_point="Rs 1,500 per collection centre per month",
        acquisition_channel="Through district dairy cooperative unions and field agents",
    ),
    "saas": dict(
        concept="B2B SaaS tool that collects customer feedback and turns it into weekly action lists",
        target_user="Indian SMEs with 10-200 employees, owners and customer support heads",
        core_problem="Customer feedback is scattered across WhatsApp, calls and Google reviews and nobody acts on it",
        expected_price_point="₹2,999 per month subscription",
        acquisition_channel="LinkedIn outreach, referrals and a free trial",
    ),
    "gibberish": dict(concept="asdf qwe zzz", target_user="asdf", core_problem="qwe zzz", expected_price_point="zzz", acquisition_channel="asdf qwe"),
    "vague": dict(concept="An app for people", target_user="Everyone who needs it", core_problem="Things are hard and slow",
                  expected_price_point="Cheap", acquisition_channel="Online marketing"),
    "london": dict(
        concept="Specialty coffee cafe with a monthly coffee subscription", target_user="Office workers in central London",
        core_problem="Good coffee near offices is expensive and queues are long", expected_price_point="£25 per month",
        acquisition_channel="Instagram and walk-in customers",
    ),
    # Edge case: "feed" here is cattle feed, not feedback software.
    "feed": dict(concept="Cattle feed delivery for dairy farmers", target_user="Small dairy farmers in Punjab villages",
                 core_problem="Farmers travel far to buy feed and pay high prices", expected_price_point="Rs 900 per bag",
                 acquisition_channel="Village dealers"),
}

# What each brief should produce; a row fails when any expectation is not met.
EXPECT: dict[str, dict] = {
    "dairy": {"sector": "AGRI_DAIRY", "unclear": False, "warning": False},
    "saas": {"domain": "B2B_SAAS", "unclear": False, "warning": False},
    "gibberish": {"unclear": True},
    "vague": {"unclear": False, "evidence_level": "low"},
    "london": {"unclear": False, "warning": True},
    "feed": {"unclear": False},
}
# Expected outcome of the domain gate: a domain, or "ASK" for a clarifying question.
# A set means any of these outcomes is acceptable (asking beats a wrong board).
EXPECT_DOMAIN = {"dairy": {"B2B_SAAS", "ASK"}, "saas": {"B2B_SAAS"}, "vague": {"ASK"},
                 "london": {"GENERAL_BUSINESS", "ASK"}, "feed": {"GENERAL_BUSINESS"}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["scores", "domain", "competitor", "unclear"])
    parser.add_argument("--brief", choices=sorted(BRIEFS), action="append", help="repeatable; default all")
    parser.add_argument("--llm", action="store_true", help="call the model API instead of stubbing it")
    parser.add_argument("--show", action="store_true", help="print sample competitor lines")
    parser.add_argument("--choice", help="answer to the clarifying question, e.g. B2B_SAAS")
    parser.add_argument("--strict", action="store_true", help="run on the golden eval set and fail on a regression")
    parser.add_argument("--min-domain-accuracy", type=float, default=None, help="with --strict domain (default: eval_grounding's gate)")
    args = parser.parse_args()
    if args.strict:
        return strict_check(args)

    from types import SimpleNamespace

    from core import llm_stage
    from core.schemas import ClarificationNeeded, CompetitorForesight, StructuredBusinessInput
    from engines.market_scoring import india_warning, market_read, unclear_idea
    from stages.competitors import generate_competitor_foresight
    from stages.domain import classify_domain_physics, domain_gate

    app = SimpleNamespace(
        StructuredBusinessInput=StructuredBusinessInput, ClarificationNeeded=ClarificationNeeded,
        CompetitorForesight=CompetitorForesight, domain_gate=domain_gate,
        classify_domain_physics=classify_domain_physics, generate_competitor_foresight=generate_competitor_foresight,
    )

    llm_calls: list[str] = []
    if not args.llm:
        def stub(stage, prompt, **_kw):
            llm_calls.append(stage)
            return None
        llm_stage.stage_model_json = stub  # every stage calls the model through this one function

    failures = 0
    for key in args.brief or list(BRIEFS):
        brief = app.StructuredBusinessInput(**BRIEFS[key])
        expect = EXPECT.get(key, {})
        started = time.time()
        got: dict = {"unclear": unclear_idea(brief) is not None, "warning": bool(india_warning(brief))}
        detail = ""
        if args.stage == "unclear" or got["unclear"]:
            detail = "asks for more detail" if got["unclear"] else "accepted"
        elif args.stage == "scores":
            read = market_read(brief, [])  # no lookalikes: pool matching only
            got.update(sector=read["sector"], evidence_level=read["evidence_level"])
            tiers = " ".join(f"{t[:4]}={len(rows)}" for t, rows in read["tiers"].items())
            detail = f"sat {read['saturation_index']} conf {read['confidence']} {read['evidence_level']} | {tiers}"
        elif args.stage == "domain":
            # Same gate as /api/generate-graph: embedding confidence first, then the domain pick.
            intent, question = app.domain_gate(brief, args.choice)
            conf = f"top {intent['top']:.3f} gap {intent['gap']:.3f} {intent['level']} | " if intent else ""
            if question is not None:
                got["domain"] = "ASK"
                detail = conf + f"ASKS ({question['reason']}): {question['question']} options={[o['domain'] for o in question['options']]}"
            else:
                try:
                    physics = app.classify_domain_physics(brief, domain_choice=args.choice, intent=intent, intent_fields=BRIEFS[key])
                    got.update(domain=physics.domain, sector=physics.sector)
                    detail = conf + f"{physics.domain} / buyer or sector: {physics.sector or '-'} | {physics.business_model}"
                except app.ClarificationNeeded as asked:
                    got["domain"] = "ASK"
                    detail = conf + f"MODEL DISAGREED, ASKS: {asked.payload['question']}"
            if not args.choice and key in EXPECT_DOMAIN:
                expect = {**expect, "domain": EXPECT_DOMAIN[key]}
        else:  # competitor
            intent, _question = app.domain_gate(brief, args.choice)
            physics = app.classify_domain_physics(brief, domain_choice=args.choice, intent=intent, intent_fields=BRIEFS[key])
            foresight = app.generate_competitor_foresight(brief, physics)
            app.CompetitorForesight.model_validate(foresight)  # raises on a bad payload
            got.update(domain=physics.domain, sector=foresight["sector"], evidence_level=foresight["evidence_level"])
            fixed_text = sum(1 for c in foresight["named_competitors"] if c["competitive_pressure"].startswith(f"{c['name']}"))
            detail = (
                f"sat {foresight['saturation_index']} conf {foresight['confidence']} {foresight['evidence_level']} | "
                f"{len(foresight['named_competitors'])} competitors, {fixed_text} with fixed text | domain {physics.domain} | wedge: {foresight['standout_wedge'][:60]}"
            )
            if args.show:
                for c in foresight["named_competitors"][:5]:
                    print(f"      {c['tier'][:4]} {c['competitive_pressure'][:170]}")
                print(f"      wedge: {foresight['standout_wedge'][:220]}")
        misses = [f"{k}={got.get(k)!r}≠{v!r}" for k, v in expect.items()
                  if k in got and (got[k] not in v if isinstance(v, set) else got[k] != v)]
        failures += bool(misses)
        status = "FAIL" if misses else "pass"
        print(f"{status:4} {key:9} {time.time() - started:5.1f}s  {detail}" + (f"  [{'; '.join(misses)}]" if misses else ""))
    if not args.llm and llm_calls:
        print(f"(model stubbed: {len(llm_calls)} call(s) skipped)")
    return 1 if failures else 0


def strict_check(args) -> int:
    """The stage on every golden brief, compared with its labels; exit 1 on a regression."""
    from contextlib import nullcontext

    from evals.citations import check_citations
    from evals.corpus import corpus_index
    from evals.dataset import load_dataset
    from evals.runner import domain_outcome, model_stubbed

    if args.stage not in ("domain", "competitor"):
        print("--strict supports the domain and competitor stages.")
        return 2
    items = load_dataset()
    failures = 0
    with (nullcontext() if args.llm else model_stubbed()):
        if args.stage == "domain":
            from evals.dataset import DOMAIN_ACCURACY_GATE
            threshold = args.min_domain_accuracy if args.min_domain_accuracy is not None else DOMAIN_ACCURACY_GATE
            right = 0
            for item in items:
                outcome = domain_outcome(item)
                ok = item.domain_ok(outcome)
                right += ok
                print(f"{'pass' if ok else 'MISS'} {item.id:24} {outcome:18} expected {item.expected_domains or []}{' or ASK' if item.ask_ok else ''}")
            accuracy = right / len(items)
            failures = accuracy < threshold
            print(f"domain accuracy {accuracy:.3f} ({right}/{len(items)}), gate {threshold:.2f}: {'FAIL' if failures else 'pass'}")
        else:
            from core.schemas import CompetitorForesight, StructuredBusinessInput
            from stages.competitors import generate_competitor_foresight
            from stages.domain import classify_domain_physics

            corpus = corpus_index()
            stage_errors = 0
            for item in items:
                if not item.expected_domains:
                    continue
                brief = StructuredBusinessInput(**item.brief.model_dump())
                physics = classify_domain_physics(brief, domain_choice=item.expected_domains[0])
                try:
                    foresight = CompetitorForesight.model_validate(generate_competitor_foresight(brief, physics)).model_dump()
                except ValueError as error:
                    # Offline, the stub's fixed competitor text can fail the schema; that is not a citation
                    # problem, so it fails the run only when the model wrote the text (--llm).
                    stage_errors += 1
                    failures += bool(args.llm)
                    print(f"ERR  {item.id:24} stage output failed validation: {str(error).splitlines()[2][:120] if len(str(error).splitlines()) > 2 else error}")
                    continue
                report = check_citations({"competitor_foresight": foresight}, corpus)
                failures += not report.ok
                print(f"{'pass' if report.ok else 'FAIL'} {item.id:24} {len(foresight['real_cases'])} cases, "
                      f"{len(report.cited_ids)} ids cited" + (f"  {report.phantoms[:3]}" if report.phantoms else ""))
            print(f"phantom-citation check: {'FAIL' if failures else 'pass'}"
                  + (f"; {stage_errors} brief(s) failed stage validation{'' if args.llm else ' with the model stubbed (not counted)'}" if stage_errors else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
