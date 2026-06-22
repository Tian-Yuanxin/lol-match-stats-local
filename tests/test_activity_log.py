# -*- coding: utf-8 -*-

from __future__ import annotations

import gc
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import app as backend_app  # noqa: E402
from db import get_conn, init_db, insert_user, list_activity_logs  # noqa: E402


class ActivityLogApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        self.orig_db_path = backend_app.DB_PATH
        backend_app.DB_PATH = self.db_path
        self.client = backend_app.app.test_client()

    def tearDown(self) -> None:
        backend_app.DB_PATH = self.orig_db_path
        self.client = None
        gc.collect()
        self.tmp.cleanup()

    def test_explicit_activity_log_uses_request_user_header(self) -> None:
        res = self.client.post(
            "/api/activity/log",
            json={"action": "login", "detail": {"page": "/"}},
            headers={"X-Lol-Stats-User": "  Alice  "},
        )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])

        logs_res = self.client.get("/api/activity/logs?limit=5")
        logs = logs_res.get_json()["data"]["logs"]

        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["actor"], "Alice")
        self.assertEqual(logs[0]["action"], "login")
        self.assertEqual(logs[0]["detail"], {"page": "/"})

    def test_mutating_api_request_is_logged_without_request_body(self) -> None:
        res = self.client.post(
            "/api/users",
            json={"secret": "do-not-log"},
            headers={"X-Lol-Stats-User": "Bob"},
        )

        self.assertEqual(res.status_code, 400)
        with get_conn(self.db_path) as conn:
            logs = list_activity_logs(conn, limit=5)

        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["actor"], "Bob")
        self.assertEqual(logs[0]["action"], "POST /api/users")
        self.assertEqual(logs[0]["status_code"], 400)
        self.assertNotIn("secret", str(logs[0].get("detail")))

    def test_activity_log_resolves_actor_from_bound_user_id_header(self) -> None:
        with get_conn(self.db_path) as conn:
            user_id = insert_user(conn, display_name="Bound Alice", puuid="puuid-alice")

        res = self.client.post(
            "/api/activity/log",
            json={"action": "login", "detail": {"page": "/"}},
            headers={"X-Lol-Stats-User-Id": str(user_id), "X-Lol-Stats-User": "Spoofed"},
        )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])

        logs_res = self.client.get("/api/activity/logs?limit=5")
        logs = logs_res.get_json()["data"]["logs"]

        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["actor"], "Bound Alice")
        self.assertEqual(logs[0]["action"], "login")


if __name__ == "__main__":
    unittest.main()
