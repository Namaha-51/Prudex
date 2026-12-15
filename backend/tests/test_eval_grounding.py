"""The golden set loads, and the citation checker catches made-up or mismatched companies."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.citations import check_citations, retrieval_recall, risk_coverage  # noqa: E402
from evals.corpus import corpus_index  # noqa: E402
from evals.dataset import load_dataset  # noqa: E402

CORPUS = {
    "yc_1": {"id": "yc_1", "name": "Alpha", "source_url": "https://www.ycombinator.com/companies/alpha", "website": "https://alpha.com"},
    "wd_Q2": {"id": "wd_Q2", "name": "Beta", "source_url": "https://www.wikidata.org/wiki/Q2", "website": ""},
}


def board(real_cases=None, precedents=None, nodes=None) -> dict:
    return {"competitor_foresight": {"real_cases": real_cases or []},
            "market_sentiment": {"market_precedents": precedents or []}, "nodes": nodes or []}


class DatasetTests(unittest.TestCase):
    def test_thirty_briefs_ten_per_category_with_real_reference_ids(self):
        briefs = load_dataset()
        self.assertEqual(len(briefs), 30)
        for category in ("proven", "failed", "ambiguous"):
            self.assertEqual(sum(1 for b in briefs if b.category == category), 10)
        corpus = corpus_index()
        for brief in briefs:
            for case_id in brief.reference_ids:
                self.assertIn(case_id, corpus, f"{brief.id}: {case_id}")


class CitationTests(unittest.TestCase):
    def test_clean_board_passes(self):
        payload = board(real_cases=[{"id": "yc_1", "name": "Alpha", "source_url": "https://www.ycombinator.com/companies/alpha"}],
                        precedents=[{"case_id": "yc_1", "source_type": "YC", "source_url": "https://www.ycombinator.com/companies/alpha"}],
                        nodes=[{"problem_statement": "Alpha [yc_1] shut down."}])
        report = check_citations(payload, CORPUS)
        self.assertTrue(report.ok, report.phantoms)
        self.assertEqual(report.unretrieved, [])

    def test_made_up_id_in_text_is_a_phantom(self):
        report = check_citations(board(nodes=[{"problem_statement": "As [yc_999] showed..."}]), CORPUS)
        self.assertFalse(report.ok)

    def test_real_but_unretrieved_id_is_flagged_not_failed(self):
        report = check_citations(board(nodes=[{"problem_statement": "Like [wd_Q2]."}]), CORPUS)
        self.assertTrue(report.ok)
        self.assertEqual(report.unretrieved, ["wd_Q2"])

    def test_wrong_name_link_or_source_is_a_phantom(self):
        payload = board(real_cases=[{"id": "yc_1", "name": "Alfa", "source_url": "https://evil.example"}],
                        precedents=[{"case_id": "yc_1", "source_type": "Wikidata", "source_url": "https://evil.example"},
                                    {"case_id": "wd_Q2", "source_type": "Wikidata", "source_url": ""}])
        phantoms = check_citations(payload, CORPUS).phantoms
        self.assertTrue(any("name" in p for p in phantoms))
        self.assertTrue(any("source_type" in p for p in phantoms))
        self.assertTrue(any("not among the retrieved" in p for p in phantoms))
        self.assertGreaterEqual(sum("source_url" in p for p in phantoms), 2)

    def test_recall_and_risk_coverage(self):
        self.assertEqual(retrieval_recall(["yc_1", "yc_3"], ["yc_1", "wd_Q2"]), 0.5)
        self.assertIsNone(retrieval_recall(["yc_1"], []))
        payload = board(nodes=[{"node_title": "Statutory compliance burden", "problem_statement": "Owners will not switch from Excel."}])
        self.assertEqual(risk_coverage(payload, ["statutory compliance", "switching from Excel", "price sensitivity"]), 2 / 3)


if __name__ == "__main__":
    unittest.main()
