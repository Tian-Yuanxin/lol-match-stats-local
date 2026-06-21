# -*- coding: utf-8 -*-

from __future__ import annotations

import unittest

from scripts.push_sgp_token_to_server import (
    build_remote_payload,
    redact_token,
    update_settings_document,
)


class PushSgpTokenToServerTests(unittest.TestCase):
    def test_update_settings_document_only_updates_sgp_token_fields(self) -> None:
        settings = {
            "database_path": "database/lol_stats.db",
            "sgp": {
                "enabled": False,
                "default_sgp_server_id": "TENCENT_CQ100",
                "entitlement_token": "",
                "league_session_token": "",
                "auto_entitlement_from_lcu": True,
            },
            "llm": {"api_key": "keep-me"},
        }

        updated = update_settings_document(
            settings,
            entitlement_token="ent-token",
            league_session_token="league-token",
        )

        self.assertIsNot(updated, settings)
        self.assertTrue(updated["sgp"]["enabled"])
        self.assertEqual(updated["sgp"]["entitlement_token"], "ent-token")
        self.assertEqual(updated["sgp"]["league_session_token"], "league-token")
        self.assertFalse(updated["sgp"]["auto_entitlement_from_lcu"])
        self.assertEqual(updated["sgp"]["default_sgp_server_id"], "TENCENT_CQ100")
        self.assertEqual(updated["llm"], {"api_key": "keep-me"})

    def test_build_remote_payload_rejects_missing_entitlement_token(self) -> None:
        with self.assertRaisesRegex(ValueError, "entitlement"):
            build_remote_payload(
                entitlement_token="",
                league_session_token="league-token",
                settings_path="/home/admin/lol-stats/config/settings.json",
            )

    def test_redact_token_never_returns_full_secret(self) -> None:
        token = "abcdefghijklmnopqrstuvwxyz"

        redacted = redact_token(token)

        self.assertEqual(redacted, "abcd...wxyz")
        self.assertNotIn(token, redacted)


if __name__ == "__main__":
    unittest.main()
