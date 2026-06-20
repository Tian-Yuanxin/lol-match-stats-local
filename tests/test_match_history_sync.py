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

import match_history_sync  # noqa: E402
from db import get_conn, init_db, insert_user  # noqa: E402


class _RaisingLcuClient:
    def __init__(self, *args, **kwargs):
        raise AssertionError("PUUID sync mode must not initialize LCU")


class _TokenLcuClient:
    connection_meta: dict[str, str] = {}

    def __init__(self, *args, **kwargs):
        pass

    def get_entitlements_token(self) -> dict[str, str]:
        return {"accessToken": "lcu-token"}


class MatchHistorySyncModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        self.puuid = "test-puuid"
        with get_conn(self.db_path) as conn:
            insert_user(
                conn,
                display_name="Tester",
                puuid=self.puuid,
                game_name="Tester",
                tag_line="TEST",
                sgp_server_id="TENCENT_TEST",
            )

        self.settings = {
            "database_path": str(self.db_path),
            "sync": {
                "page_size": 20,
                "max_games_per_sync": 1,
                "party_min_bound_players": 2,
            },
            "sgp": {
                "enabled": True,
                "entitlement_token": "",
                "league_session_token": "",
                "servers": {
                    "TENCENT_TEST": {
                        "match_history_base": "https://sgp.example.test/match-history-query/v1",
                    }
                },
            },
        }
        self._orig = {
            "LcuClient": match_history_sync.LcuClient,
            "load_or_fetch_champion_map": match_history_sync.load_or_fetch_champion_map,
            "load_or_fetch_icon_key_map": match_history_sync.load_or_fetch_icon_key_map,
            "_sync_user_matches_sgp": match_history_sync._sync_user_matches_sgp,
        }
        match_history_sync.LcuClient = _RaisingLcuClient
        match_history_sync.load_or_fetch_champion_map = lambda _path: {}
        match_history_sync.load_or_fetch_icon_key_map = lambda _path: {}

    def tearDown(self) -> None:
        for name, value in self._orig.items():
            setattr(match_history_sync, name, value)
        gc.collect()
        self.tmp.cleanup()

    def test_puuid_mode_missing_manual_token_does_not_touch_lcu(self) -> None:
        self.settings["sgp"]["auto_entitlement_from_lcu"] = False

        res = match_history_sync.sync_user_matches(
            self.db_path,
            self.settings,
            self.puuid,
            sync_mode="puuid",
            max_games=1,
        )

        self.assertFalse(res["ok"])
        self.assertEqual(res["sync_mode"], "puuid")
        self.assertEqual(res["resolved_sgp_server_id"], "TENCENT_TEST")
        self.assertIn("PUUID 直连", res["error"])
        self.assertIn("sgp.entitlement_token", res["error"])

    def test_puuid_mode_can_use_lcu_only_to_fetch_missing_token(self) -> None:
        captured: dict[str, object] = {}

        def fake_sgp_sync(db_path, target_puuid, **kwargs):
            captured.update(kwargs)
            return {
                "ok": True,
                "sync_mode": kwargs["sync_mode"],
                "match_history_source": "sgp",
                "resolved_sgp_server_id": kwargs["sgp_server_id"],
                "lcu_client_is_none": kwargs["lcu_client"] is None,
                "token_source": kwargs["token_source"],
            }

        match_history_sync.LcuClient = _TokenLcuClient
        match_history_sync._sync_user_matches_sgp = fake_sgp_sync

        res = match_history_sync.sync_user_matches(
            self.db_path,
            self.settings,
            self.puuid,
            sync_mode="puuid",
            max_games=1,
        )

        self.assertTrue(res["ok"])
        self.assertEqual(res["token_source"], "lcu")
        self.assertTrue(res["lcu_client_is_none"])
        self.assertIsNone(captured["lcu_client"])
        self.assertEqual(captured["entitlement"], "lcu-token")

    def test_puuid_mode_passes_none_lcu_client_to_sgp_sync(self) -> None:
        captured: dict[str, object] = {}

        def fake_sgp_sync(db_path, target_puuid, **kwargs):
            captured.update(kwargs)
            return {
                "ok": True,
                "sync_mode": kwargs["sync_mode"],
                "match_history_source": "sgp",
                "resolved_sgp_server_id": kwargs["sgp_server_id"],
                "lcu_client_is_none": kwargs["lcu_client"] is None,
                "token_source": kwargs["token_source"],
            }

        self.settings["sgp"]["entitlement_token"] = "manual-token"
        match_history_sync._sync_user_matches_sgp = fake_sgp_sync

        res = match_history_sync.sync_user_matches(
            self.db_path,
            self.settings,
            self.puuid,
            sync_mode="puuid",
            max_games=1,
        )

        self.assertTrue(res["ok"])
        self.assertEqual(res["sync_mode"], "puuid")
        self.assertEqual(res["token_source"], "manual")
        self.assertTrue(res["lcu_client_is_none"])
        self.assertIsNone(captured["lcu_client"])
        self.assertEqual(captured["entitlement"], "manual-token")


if __name__ == "__main__":
    unittest.main()
