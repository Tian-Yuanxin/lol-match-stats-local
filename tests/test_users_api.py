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
from db import get_conn, init_db, insert_user  # noqa: E402


class UsersApiTests(unittest.TestCase):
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

    def test_patch_user_updates_display_name_without_changing_binding(self) -> None:
        with get_conn(self.db_path) as conn:
            user_id = insert_user(
                conn,
                display_name="Old Name",
                puuid="puuid-user",
                game_name="GameName",
                tag_line="CN",
                sgp_server_id="TENCENT_HN10",
            )

        res = self.client.patch(
            f"/api/users/{user_id}",
            json={"display_name": "New Name"},
            headers={"X-Lol-Stats-User": "Admin"},
        )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        user = body["data"]
        self.assertEqual(user["display_name"], "New Name")
        self.assertEqual(user["puuid"], "puuid-user")
        self.assertEqual(user["game_name"], "GameName")
        self.assertEqual(user["tag_line"], "CN")
        self.assertEqual(user["sgp_server_id"], "TENCENT_HN10")

        listed = self.client.get("/api/users").get_json()["data"]
        self.assertEqual(listed[0]["display_name"], "New Name")

    def test_patch_user_rejects_blank_display_name(self) -> None:
        with get_conn(self.db_path) as conn:
            user_id = insert_user(conn, display_name="Old Name", puuid="puuid-user")

        res = self.client.patch(
            f"/api/users/{user_id}",
            json={"display_name": "   "},
            headers={"X-Lol-Stats-User": "Admin"},
        )

        self.assertEqual(res.status_code, 400)
        self.assertFalse(res.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
