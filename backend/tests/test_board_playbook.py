"""Issues a, h, o: idea-first board, de-duplication, board-linked playbook with no template.

cd backend && .venv/bin/python -m unittest discover tests
The model is stubbed; personas and the domain use their offline paths.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import llm_stage  # noqa: E402
from core.brief import sanitize_input  # noqa: E402
from core.config import DOMAIN_RULES, ISSUE_AREAS  # noqa: E402
from core.schemas import FounderPlaybook, PlaybookUnavailable, StructuredBusinessInput  # noqa: E402
from engines import dedup  # noqa: E402
from stages.board import FROM_BRIEF, FROM_MODEL_AND_PANEL  # noqa: E402

PAYROLL = {
    "concept": "Payroll API that lets Indian HR software run salary payouts, TDS and PF deductions automatically",
    "target_user": "HR software vendors and finance heads at mid-market companies with 200-2,000 employees",
    "core_problem": "Payroll teams reconcile bank payouts, TDS and PF filings by hand every month and miss statutory deadlines",
    "acquisition_channel": "Direct sales to HR software vendors and integration partnerships",
    "expected_price_point": "Rs 40 per employee per month billed to the platform",
}
INVESTING = {
    "concept": "Micro-investing app that rounds up UPI spends and invests the spare change into index funds",
    "target_user": "Salaried first-time investors aged 22-30 in Indian metro cities",
    "core_problem": "Young earners want to start investing but find mutual fund apps confusing and never set up an SIP",
    "acquisition_channel": "Instagram finance creators and referral rewards",
    "expected_price_point": "Rs 49 per month subscription",
}
WEDGE = {"standout_wedge": "Built for Indian statutory rules from day one.", "real_cases": []}


def offline(*_args, **_kwargs):
    return None


def fake_embedder(texts):
    """Bag-of-words vectors: deterministic and fast, enough to test the clustering logic."""
    vocab = sorted({word for text in texts for word in dedup.tokens(text)})
    index = {word: i for i, word in enumerate(vocab)}
    vectors = np.zeros((len(texts), max(1, len(vocab))), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in dedup.tokens(text):
            vectors[row, index[word]] = 1.0
    return vectors


def build_context(raw: dict):
    from stages.domain import classify_domain_physics
    from stages.mechanics import extract_mechanics
    from stages.objections import objection_clusters
    from stages.personas import generate_icp_personas

    brief = sanitize_input(StructuredBusinessInput(**raw))
    with mock.patch.object(llm_stage, "stage_model_json", offline):
        physics = classify_domain_physics(brief, domain_choice="FINTECH")
        icps = generate_icp_personas(brief, physics)
        mechanics = extract_mechanics(brief)
    return brief, physics, icps, mechanics, objection_clusters(icps, embedder=fake_embedder)


class DedupTest(unittest.TestCase):
    def test_paraphrased_objections_merge_with_weight(self):
        from stages.objections import objection_clusters
        personas = [
            {"name": f"P{i}", "sentiment": "SKEPTICAL", "top_issue": text, "verdict": f"quote {i}", "would_win_me": "", "segment": "s"}
            for i, text in enumerate([
                "Too expensive at Rs 40 per employee per month",
                "Rs 40 per employee per month is too expensive",
                "Integration with our bank takes months",
            ])
        ] + [{"name": "Fan", "sentiment": "POSITIVE", "top_issue": "none", "verdict": "", "segment": "s"}]
        clusters = objection_clusters(personas, embedder=fake_embedder)
        self.assertEqual([c["weight"] for c in clusters], [2, 1])
        self.assertEqual(clusters[0]["panel_size"], 4)
        self.assertEqual(len(clusters[0]["evidence"]), 2)

    def test_falls_back_to_token_overlap_when_embeddings_fail(self):
        def broken(_texts):
            raise RuntimeError("model missing")
        sim = dedup.similarity(["late salary payouts", "salary payouts late"], embedder=broken)
        self.assertEqual(sim.method, "jaccard")
        self.assertGreaterEqual(sim.matrix[0, 1], 0.99)


class IdeaFirstBoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payroll = build_context(PAYROLL)
        cls.investing = build_context(INVESTING)

    def board(self, context, model=offline):
        from stages.board import generate_friction_graph
        brief, physics, icps, mechanics, clusters = context
        with mock.patch.object(llm_stage, "stage_model_json", model), mock.patch("stages.board.similarity", lambda texts, embedder=None: dedup.similarity(texts, fake_embedder)):
            return generate_friction_graph(brief, icps, copy.deepcopy(WEDGE), physics, mechanics, clusters, max_attempts=1)

    def titles(self, graph):
        return {node["node_title"] for node in graph["nodes"] if node["level"] > 1}

    def test_domain_rules_have_blind_spots_not_title_blueprints(self):
        for rules in DOMAIN_RULES.values():
            self.assertNotIn("blueprint", rules)
            self.assertGreaterEqual(len(rules["blind_spots"]), 4)

    def test_same_domain_different_ideas_get_different_boards(self):
        payroll, investing = self.board(self.payroll), self.board(self.investing)
        for graph in (payroll, investing):
            self.assertEqual(len(graph["nodes"]), 21)
            self.assertEqual(len(self.titles(graph)), 18, "no repeated titles on one board")
        topics = [{n["node_title"] for n in graph["nodes"] if n["level"] == 2} for graph in (payroll, investing)]
        self.assertFalse(topics[0] & topics[1], "topics come from each idea's own mechanics")
        # Only domain blind spots may repeat across two ideas in one domain (the old blueprint repeated all 18).
        self.assertLessEqual(len(self.titles(payroll) & self.titles(investing)), 6)

    def test_board_prompt_carries_mechanics_and_blind_spot_audit(self):
        prompts = []
        def capture(stage, prompt, **_kwargs):
            prompts.append((stage, prompt))
        self.board(self.payroll, capture)
        stage, prompt = prompts[0]
        self.assertEqual(stage, "stage-3-board")
        self.assertIn("FACTS PULLED FROM THE BRIEF", prompt)
        for fact in self.payroll[3].as_prompt_dict().values():
            self.assertIn(json.dumps(fact, ensure_ascii=False), prompt)
        self.assertIn("THINGS FOUNDERS IN THIS FIELD FORGET", prompt)
        for blind_spot in DOMAIN_RULES["FINTECH"]["blind_spots"]:
            self.assertIn(blind_spot, prompt)
        for area, (_pillar, _mechanic, question, _words) in ISSUE_AREAS.items():
            self.assertIn(f'"{area}": {question}', prompt)
        self.assertNotIn("Prudex", prompt)

    def test_generic_and_duplicate_model_branches_are_replaced(self):
        good = {
            "issue_area": "price", "objection_id": "",
            "topic_title": "Per-Employee Pricing for HR Platforms", "advantage_title": "HR Vendors Pass Fee to Clients",
            "friction_title": "Vendors Refuse Rs 40 Per Employee",
            "problem_statement": "HR software vendors resell payroll at thin margins and resist a per-employee fee they cannot mark up.",
            "detailed_analysis": "If vendors absorb Rs 40 per employee their margin falls, so they delay integration and the payout volume never arrives.",
            "suggested_solution": [
                "Price the first 500 employees per vendor at zero so integration ships before procurement asks for a discount.",
                "The vendor's product head signs off on a 60-day usage review where payout success above 98% triggers billing.",
                "This prevents the integration from stalling in a pricing negotiation before any salaries flow through it.",
            ],
        }
        generic = dict(good, issue_area="trust", topic_title="Customer Acquisition Risk", advantage_title="Strong Demand", friction_title="Market Risk")
        duplicate = dict(good, issue_area="daily_delivery", topic_title="Per-Employee Pricing for HR Platforms")
        board = self.board(self.payroll, lambda *a, **k: {"branches": [good, generic, duplicate]})
        titles = self.titles(board)
        self.assertIn("Vendors Refuse Rs 40 Per Employee", titles)
        self.assertNotIn("Customer Acquisition Risk", titles)
        self.assertEqual(len(titles), 18)
        friction = next(node for node in board["nodes"] if node["node_title"] == "Vendors Refuse Rs 40 Per Employee")
        self.assertEqual(friction["node_status"], "RED")
        # Only the good branch is the model's; the generic one, the repeat and the gaps come from the brief.
        red = [node for node in board["nodes"] if node["level"] == 4]
        self.assertEqual([node["id"] for node in red if node["source_tag"] == FROM_MODEL_AND_PANEL], [friction["id"]])
        self.assertEqual(sum(node["source_tag"] == FROM_BRIEF for node in red), 5)
        self.assertNotIn("Prudex", " ".join(node["source_tag"] for node in board["nodes"]))

    def test_heaviest_objection_carries_consensus_weight(self):
        board = self.board(self.payroll)
        weights = [node["consensus_weight"] for node in board["nodes"] if node["level"] == 4]
        self.assertGreater(max(weights), 1)
        heaviest = max((node for node in board["nodes"] if node["level"] == 4), key=lambda node: node["consensus_weight"])
        self.assertRegex(heaviest["consensus_label"], r"^Flagged by \d+/\d+ voices$")


def valid_playbook(targets):
    def move(n, methodology):
        return {"sequence": n, "methodology": methodology, "action": f"Sign {n + 2} HR software vendors to a payout pilot covering {n * 150} employees",
                "operating_detail": f"Your integration lead runs pilot {n} with weekly payout reconciliation", "success_signal": f"{97 + n % 2}% payouts settle on salary day",
                "failure_trigger": f"More than {n + 1} missed TDS deadlines in a month"}
    words = ["payout", "filing", "integration", "reconciliation", "deduction", "settlement", "renewal", "support", "onboarding", "audit", "refund", "latency"]
    return {
        "investment_thesis": "Statutory payroll is mandatory and painful; an API that files on time becomes infrastructure for HR platforms.",
        "zero_to_one_moves": [move(n, "ZERO_TO_ONE") for n in range(1, 5)],
        "shoe_dog_execution": [move(n, "SHOE_DOG") for n in range(5, 9)],
        "metrics": [{"metric": f"{word.title()} health", "test_boundary": f">= {90 + i % 9}% of {word} events clean within {i + 2} days",
                     "cadence": "weekly", "owner": "Ops lead", "why_it_matters": f"Shows whether {word} holds at volume."} for i, word in enumerate(words[:8])],
        "first_30_days": [f"Days {i * 5 + 1}-{i * 5 + 5}: close {word} gaps with {i + 2} pilot vendors" for i, word in enumerate(words[:6])],
        "failure_conditions": [f"{word.title()} errors above {i + 2}% for two cycles" for i, word in enumerate(words[:4])],
        "capital_discipline": "Hold sales hiring until 3 vendors renew after 90 days.",
        "core_kpis": [f"{word.title()} success >= {95 + i % 4}% per month" for i, word in enumerate(words[:6])],
        "hard_data_metrics": [f"{word.title()} cost < Rs {10 + i} per employee" for i, word in enumerate(words[6:12])],
        "tactical_execution": [f"Owner {role}: fix {word} in {i + 3} days" for i, (role, word) in enumerate(zip(["CTO", "COO", "CFO", "PM", "Sales", "Support"], words))],
        "mvp_definition": "Salary payout plus TDS deduction for one HR platform.",
        "north_star_metric": "Employees paid on time — 99% monthly",
        "cheat_sheet_notes": [],
        "steps": [{"target_node_id": target, "concrete_action": f"Your team pilots the fix for {target} with two HR vendors before pricing talks.",
                   "validation_metric": f">= {80 + i}% of pilot payouts settle on salary day", "timeframe": f"{14 + i * 7} days"} for i, target in enumerate(targets)],
    }


class GroundedPlaybookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = build_context(PAYROLL)
        brief, physics, icps, mechanics, clusters = cls.context
        from stages.board import generate_friction_graph
        with mock.patch.object(llm_stage, "stage_model_json", offline):
            cls.graph = generate_friction_graph(brief, icps, copy.deepcopy(WEDGE), physics, mechanics, clusters, max_attempts=1)
        from stages.playbook import top_risk_nodes
        cls.risks = top_risk_nodes(cls.graph)

    def run_playbook(self, replies):
        from stages.playbook import generate_founder_playbook
        brief, physics, icps, _, _ = self.context
        calls = []
        def model(stage, prompt, **_kwargs):
            calls.append(prompt)
            return copy.deepcopy(replies[min(len(calls), len(replies)) - 1])
        with mock.patch.object(llm_stage, "stage_model_json", model):
            result = generate_founder_playbook(brief, icps, copy.deepcopy(WEDGE), self.graph, physics, [])
        return result, calls

    def test_risks_are_sorted_by_consensus_weight(self):
        weights = [next(n for n in self.graph["nodes"] if n["id"] == risk["id"])["consensus_weight"] for risk in self.risks]
        self.assertEqual(weights, sorted(weights, reverse=True))
        self.assertLessEqual(len(self.risks), 5)

    def test_valid_playbook_links_steps_to_board_nodes(self):
        result, calls = self.run_playbook([valid_playbook([r["id"] for r in self.risks[:3]])])
        self.assertEqual(len(calls), 1)
        self.assertIn(self.risks[0]["title"], calls[0])
        self.assertEqual([step["target_node_id"] for step in result["steps"]], [r["id"] for r in self.risks[:3]])

    def test_model_down_raises_instead_of_template(self):
        with self.assertRaises(PlaybookUnavailable):
            self.run_playbook([None])

    def test_brand_leak_is_repaired_keeping_good_fields(self):
        leaky = valid_playbook([r["id"] for r in self.risks[:3]])
        leaky["capital_discipline"] = "Prudex's advice: hold hiring until 3 vendors renew."
        fixed = {"capital_discipline": "Hold hiring until 3 vendors renew after 90 days."}
        result, calls = self.run_playbook([leaky, fixed])
        self.assertEqual(len(calls), 2)
        self.assertIn("capital_discipline", calls[1].split("Return exactly this JSON shape")[1].split("These keys")[0])
        self.assertNotIn('"core_kpis"', calls[1].split("Return exactly this JSON shape")[1].split("These keys")[0])
        self.assertNotRegex(str(result), r"(?i)\bprudex\b")

    def test_steps_must_target_board_nodes(self):
        bad = valid_playbook(["friction_99", "friction_98", "friction_97"])
        with self.assertRaises(PlaybookUnavailable):
            self.run_playbook([bad])

    def test_schema_rejects_placeholder_numbers(self):
        playbook = valid_playbook([r["id"] for r in self.risks[:3]])
        playbook["core_kpis"][0] = "Retention above X% by month N"
        with self.assertRaises(ValueError):
            FounderPlaybook.model_validate(playbook)


class RouteTest(unittest.TestCase):
    def test_playbook_failure_is_a_502(self):
        from fastapi.testclient import TestClient
        from api import routes
        import main
        def fail(*_args, **_kwargs):
            raise PlaybookUnavailable("The founder playbook could not be generated reliably for this board. Please retry.")
        with mock.patch.object(routes, "compile_war_room_payload", fail), mock.patch.object(routes, "domain_gate", lambda *a, **k: ({}, None)), \
                mock.patch.object(routes, "unclear_idea", lambda *a, **k: None, create=True):
            response = TestClient(main.app).post("/api/generate-graph", json={"prompt": '{"business_simulation": %s}' % __import__("json").dumps(PAYROLL)})
        self.assertEqual(response.status_code, 502, response.text)
        self.assertIn("retry", response.json()["detail"].lower())


if __name__ == "__main__":
    unittest.main()
