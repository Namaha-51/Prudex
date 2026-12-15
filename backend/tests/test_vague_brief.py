"""A brief made only of generic words is asked for more detail; real briefs still get a board."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.schemas import StructuredBusinessInput  # noqa: E402
from engines.market_scoring import unclear_idea  # noqa: E402

VAGUE = dict(concept="An app that helps people", target_user="Everyone", core_problem="Things are hard",
             expected_price_point="Free", acquisition_channel="Social media")
DAIRY = dict(concept="Mobile app for a dairy cooperative to record milk collection, fat percentage and farmer payments",
             target_user="Village milk collection centres and dairy farmers in Anand, Gujarat",
             core_problem="Milk quantity and fat are written in paper registers, payments to farmers are late and disputes are common",
             expected_price_point="Rs 1,500 per collection centre per month",
             acquisition_channel="Through district dairy cooperative unions and field agents")


class VagueBriefTests(unittest.TestCase):
    def test_generic_brief_asks_for_detail(self):
        message = unclear_idea(StructuredBusinessInput(**VAGUE))
        self.assertIsNotNone(message)
        self.assertEqual(message["code"], "UNCLEAR_IDEA")

    def test_specific_brief_is_accepted(self):
        self.assertIsNone(unclear_idea(StructuredBusinessInput(**DAIRY)))


if __name__ == "__main__":
    unittest.main()
