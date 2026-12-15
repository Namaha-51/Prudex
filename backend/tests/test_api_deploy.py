"""Deployment guards: health probes, API key, CORS from settings, and the saved-board API."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from core.settings import Settings, SettingsError, load_settings  # noqa: E402
from main import create_app  # noqa: E402

CLIENT_A = "client-aaaaaaaaaaaaaaaa"
CLIENT_B = "client-bbbbbbbbbbbbbbbb"


def settings(tmp: str, api_key: str = "") -> Settings:
    return Settings(environment="development", allowed_origins=("https://app.example",),
                    api_key=api_key, database_url=f"sqlite:///{tmp}/boards.db")


class ApiTestCase(unittest.TestCase):
    api_key = ""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(settings(self.tmp.name, self.api_key)))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()


class HealthAndAuthTests(ApiTestCase):
    api_key = "secret-key"

    def test_health_needs_no_key(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/health/ready").json()["database"], "ok")

    def test_model_routes_need_the_key(self):
        response = self.client.post("/api/generate-graph", json={"prompt": "x"})
        self.assertEqual(response.status_code, 401)
        response = self.client.post("/api/market-oracle", json={}, headers={"X-API-Key": "wrong"})
        self.assertEqual(response.status_code, 401)

    def test_right_key_reaches_the_handler(self):
        response = self.client.post("/api/generate-graph", json={"prompt": "  "}, headers={"X-API-Key": "secret-key"})
        self.assertEqual(response.status_code, 400)  # the handler's own empty-prompt check

    def test_cors_uses_configured_origins(self):
        allowed = self.client.options("/health", headers={"Origin": "https://app.example", "Access-Control-Request-Method": "GET"})
        self.assertEqual(allowed.headers.get("access-control-allow-origin"), "https://app.example")
        blocked = self.client.options("/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
        self.assertIsNone(blocked.headers.get("access-control-allow-origin"))


class BoardApiTests(ApiTestCase):
    def headers(self, client=CLIENT_A):
        return {"X-Prudex-Client": client}

    def test_save_list_load_delete(self):
        board = {"nodes": [{"id": "n1"}], "edges": []}
        saved = self.client.put("/api/boards/board-0001", json={"title": "Dairy app", "graph": board}, headers=self.headers())
        self.assertEqual(saved.status_code, 200, saved.text)
        listed = self.client.get("/api/boards", headers=self.headers()).json()
        self.assertEqual([b["id"] for b in listed], ["board-0001"])
        self.assertEqual(self.client.get("/api/boards/board-0001", headers=self.headers()).json(), board)
        self.assertEqual(self.client.delete("/api/boards/board-0001", headers=self.headers()).status_code, 204)
        self.assertEqual(self.client.get("/api/boards/board-0001", headers=self.headers()).status_code, 404)

    def test_save_is_idempotent_and_keeps_created_at(self):
        first = self.client.put("/api/boards/board-0002", json={"title": "v1", "graph": {}}, headers=self.headers()).json()
        second = self.client.put("/api/boards/board-0002", json={"title": "v2", "graph": {"a": 1}}, headers=self.headers()).json()
        self.assertEqual(first["created_at"], second["created_at"])
        self.assertEqual(second["title"], "v2")

    def test_boards_are_private_to_their_client(self):
        self.client.put("/api/boards/board-0003", json={"title": "mine", "graph": {}}, headers=self.headers(CLIENT_A))
        self.assertEqual(self.client.get("/api/boards", headers=self.headers(CLIENT_B)).json(), [])
        self.assertEqual(self.client.get("/api/boards/board-0003", headers=self.headers(CLIENT_B)).status_code, 404)
        overwrite = self.client.put("/api/boards/board-0003", json={"title": "theirs", "graph": {}}, headers=self.headers(CLIENT_B))
        self.assertEqual(overwrite.status_code, 404)
        self.assertEqual(self.client.delete("/api/boards/board-0003", headers=self.headers(CLIENT_B)).status_code, 404)

    def test_client_header_is_required(self):
        self.assertEqual(self.client.get("/api/boards").status_code, 400)
        self.assertEqual(self.client.get("/api/boards", headers={"X-Prudex-Client": "short"}).status_code, 400)


class SettingsTests(unittest.TestCase):
    def load(self, env: dict) -> Settings:
        with mock.patch.dict(os.environ, env, clear=False), mock.patch("core.settings.read_env_file", return_value={}):
            return load_settings()

    def test_development_defaults(self):
        loaded = self.load({"PRUDEX_ENV": "", "ALLOWED_ORIGINS": "", "PRUDEX_API_KEY": "", "DATABASE_URL": ""})
        self.assertIn("http://localhost:3000", loaded.allowed_origins)
        self.assertTrue(loaded.database_url.startswith("sqlite:///"))

    def test_origins_from_env(self):
        loaded = self.load({"ALLOWED_ORIGINS": "https://a.example/, https://b.example"})
        self.assertEqual(loaded.allowed_origins, ("https://a.example", "https://b.example"))

    def test_production_refuses_to_run_open(self):
        with self.assertRaises(SettingsError):
            self.load({"PRUDEX_ENV": "production", "PRUDEX_API_KEY": "", "DATABASE_URL": "postgresql://x"})
        with self.assertRaises(SettingsError):
            self.load({"PRUDEX_ENV": "production", "PRUDEX_API_KEY": "k", "DATABASE_URL": ""})


if __name__ == "__main__":
    unittest.main()
