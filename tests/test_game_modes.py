# -*- coding: utf-8 -*-

from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import game_modes  # noqa: E402


class GameModeBucketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.orig_cfg_cache = game_modes._cfg_cache
        game_modes._cfg_cache = {
            "default_bucket": "other",
            "map_id_to_bucket": {"11": "sr_like", "12": "aram_like", "30": "arena_like"},
            "queue_id_to_bucket": {"2400": "aram_like", "1700": "arena_like"},
            "game_mode_to_bucket": {"KIWI": "aram_like", "CHERRY": "arena_like"},
            "queue_display_names": {},
        }

    def tearDown(self) -> None:
        game_modes._cfg_cache = self.orig_cfg_cache

    def test_queue_id_overrides_conflicting_map_id(self) -> None:
        self.assertEqual(game_modes.resolve_mode_bucket(30, 2400, "KIWI"), "aram_like")

    def test_sql_mode_bucket_uses_same_queue_priority(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE TABLE battle (map_id INTEGER, queue_id INTEGER, game_mode TEXT)")
            conn.execute("INSERT INTO battle VALUES (30, 2400, 'KIWI')")

            aram_count = conn.execute(
                f"SELECT COUNT(*) FROM battle WHERE {game_modes.sql_mode_bucket_predicate('aram_like')}"
            ).fetchone()[0]
            arena_count = conn.execute(
                f"SELECT COUNT(*) FROM battle WHERE {game_modes.sql_mode_bucket_predicate('arena_like')}"
            ).fetchone()[0]
        finally:
            conn.close()

        self.assertEqual(aram_count, 1)
        self.assertEqual(arena_count, 0)

    def test_meta_response_documents_resolution_order(self) -> None:
        self.assertEqual(
            game_modes.meta_response()["resolution_order"],
            ["queue_id", "map_id", "game_mode"],
        )


if __name__ == "__main__":
    unittest.main()
