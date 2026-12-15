"""Market precedents come only from real corpus records: no padding, explicit provenance."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.schemas import MarketPrecedent  # noqa: E402
from engines.case_engine import source_type_for  # noqa: E402
from stages.evidence import market_precedents  # noqa: E402


def case(case_id: str, similarity: float, **extra) -> dict:
    return {
        "id": case_id, "name": f"Company {case_id}", "outcome": "shut down", "one_liner": "Does a thing",
        "description": "Longer text.", "launched_year": 2019, "similarity": similarity,
        "source": "Wikidata" if case_id.startswith("wd_") else "YC company directory via yc-oss/api",
        "source_url": f"https://example.org/{case_id}", **extra,
    }


class MarketPrecedentTests(unittest.TestCase):
    def test_no_cases_means_no_precedents(self):
        self.assertEqual(market_precedents({"real_cases": []}), [])
        self.assertEqual(market_precedents({}), [])

    def test_one_case_is_not_padded(self):
        notes = market_precedents({"real_cases": [case("yc_12", 0.7)]})
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["source_type"], "YC")
        MarketPrecedent.model_validate(notes[0])

    def test_closest_first_with_provenance(self):
        notes = market_precedents({"real_cases": [case("yc_1", 0.5), case("wd_Q9", 0.8)]})
        self.assertEqual([n["case_id"] for n in notes], ["wd_Q9", "yc_1"])
        self.assertEqual(notes[0]["source_type"], "Wikidata")
        self.assertEqual(notes[0]["source_url"], "https://example.org/wd_Q9")

    def test_record_from_unknown_source_is_dropped(self):
        notes = market_precedents({"real_cases": [case("made_up_3", 0.9), case("yc_4", 0.4)]})
        self.assertEqual([n["case_id"] for n in notes], ["yc_4"])

    def test_limit(self):
        cases = [case(f"yc_{i}", i / 10) for i in range(9)]
        self.assertEqual(len(market_precedents({"real_cases": cases})), 6)

    def test_source_type_for(self):
        self.assertEqual(source_type_for("yc_5"), "YC")
        self.assertEqual(source_type_for("wd_Q101"), "Wikidata")
        with self.assertRaises(ValueError):
            source_type_for("reddit_1")


if __name__ == "__main__":
    unittest.main()
