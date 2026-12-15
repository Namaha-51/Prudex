"""cd backend && .venv/bin/python -m unittest discover tests"""
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import llm_client


def reply(status: int, content: str = "") -> mock.Mock:
    response = mock.Mock(status_code=status, headers={"Retry-After": "0"})
    response.json.return_value = {"choices": [{"message": {"content": content}}]}
    return response


class LLMClientTest(unittest.TestCase):
    def test_retries_rate_limit_then_returns_text(self):
        with mock.patch.dict(os.environ, {"PRUDEX_LLM_API_KEY": "test"}), \
                mock.patch.object(llm_client.requests, "post", side_effect=[reply(429), reply(200, "<think>x</think>{}")]) as post:
            self.assertEqual(llm_client.llm_json("p", max_tokens=5, temperature=0), "{}")
            self.assertEqual(post.call_count, 2)

    def test_missing_key_raises_value_error(self):
        with mock.patch.dict(os.environ, {"PRUDEX_LLM_API_KEY": ""}), mock.patch.object(llm_client, "_env_file", return_value={}):
            with self.assertRaises(ValueError):
                llm_client.llm_text("p", max_tokens=5, temperature=0)


if __name__ == "__main__":
    unittest.main()
