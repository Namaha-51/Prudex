"""Lookalike companies reach the API typed, with provenance, and every corpus status fits the schema."""
import json
from pathlib import Path
import sys
import typing
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError  # noqa: E402

from core.schemas import RealCase  # noqa: E402
from engines.case_engine import KNOWLEDGE_DIR, CaseEngine  # noqa: E402

RECORD = {"id": "yc_5", "name": "CircuitHub", "one_liner": "On-demand electronics", "description": "x", "status": "Active",
          "outcome": "still operating", "batch": "Winter 2012", "launched_year": 2011, "industry": "Industrials",
          "subindustry": "", "regions": ["United Kingdom"], "team_size": 58, "website": "https://circuithub.com",
          "source_url": "https://www.ycombinator.com/companies/circuithub", "similarity": 0.61,
          "source": "YC company directory via yc-oss/api", "source_kind": "startup"}


class RealCaseTests(unittest.TestCase):
    def test_case_match_dict_validates_with_source_type(self):
        case = RealCase.model_validate(RECORD)
        self.assertEqual(case.source_type, "YC")
        wd = RealCase.model_validate({**RECORD, "id": "wd_Q42", "source": "Wikidata", "source_kind": "established"})
        self.assertEqual(wd.source_type, "Wikidata")

    def test_model_cannot_claim_a_source(self):
        case = RealCase.model_validate({**RECORD, "source_type": "Wikidata"})
        self.assertEqual(case.source_type, "YC")

    def test_unknown_id_or_status_is_rejected(self):
        with self.assertRaises(ValidationError):
            RealCase.model_validate({**RECORD, "id": "reddit_9"})
        with self.assertRaises(ValidationError):
            RealCase.model_validate({**RECORD, "status": "Thriving"})

    def test_every_corpus_status_and_engine_match_fits_the_schema(self):
        allowed = set(typing.get_args(RealCase.model_fields["status"].annotation))
        for path in sorted(KNOWLEDGE_DIR.glob("companies*.json")):
            statuses = {record["status"] for record in json.loads(path.read_text(encoding="utf-8"))}
            self.assertLessEqual(statuses, allowed, path.name)
        record = {**RECORD, "description": "d"}
        RealCase.model_validate(CaseEngine._to_match(record, 0.5).to_dict())


if __name__ == "__main__":
    unittest.main()
