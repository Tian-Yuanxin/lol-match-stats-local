# -*- coding: utf-8 -*-

from __future__ import annotations

import gc
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import app as backend_app  # noqa: E402
from db import get_conn, init_db, insert_battle_details_batch, insert_battle_ignore, insert_user  # noqa: E402


def ms(y: int, m: int, d: int) -> int:
    return int(datetime(y, m, d, 4, 0, tzinfo=timezone.utc).timestamp() * 1000)


class UserActivityApiTests(unittest.TestCase):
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

    def add_game(
        self,
        conn,
        user_id: int,
        *,
        game_id: int,
        game_creation: int,
        champion_id: int,
        champion_name: str,
        win: int,
        puuid: str = "puuid-main",
    ) -> None:
        battle_id = insert_battle_ignore(
            conn,
            {
                "game_id": game_id,
                "game_creation": game_creation,
                "queue_id": 420,
                "game_mode": "CLASSIC",
                "map_id": 11,
                "game_duration": 1800,
                "platform_id": "HN10",
            },
        )
        insert_battle_details_batch(
            conn,
            [
                {
                    "battle_id": battle_id,
                    "user_row_id": user_id,
                    "puuid": puuid,
                    "summoner_display": "Main",
                    "champion_id": champion_id,
                    "champion_name": champion_name,
                    "team_id": 100,
                    "lane_cn": "中单",
                    "kills": 10,
                    "deaths": 2,
                    "assists": 8,
                    "gold_earned": 12000,
                    "cs": 180,
                    "win": win,
                    "vision_score": 20,
                    "total_damage": 30000,
                    "total_player_score": 0,
                    "total_score_rank": None,
                    "team_kills": 30,
                    "kill_participation": 0.6,
                    "is_mvp_approx": 0,
                    "stats_json": None,
                }
            ],
        )

    def test_user_activity_returns_full_history_and_recent_7_day_heroes(self) -> None:
        with get_conn(self.db_path) as conn:
            user_id = insert_user(conn, display_name="Main", puuid="puuid-main")
            self.add_game(conn, user_id, game_id=1, game_creation=ms(2024, 1, 5), champion_id=103, champion_name="九尾妖狐", win=1)
            self.add_game(conn, user_id, game_id=2, game_creation=ms(2026, 6, 9), champion_id=104, champion_name="法外狂徒", win=1)
            self.add_game(conn, user_id, game_id=3, game_creation=ms(2026, 6, 11), champion_id=104, champion_name="法外狂徒", win=0)

        res = self.client.get(f"/api/users/{user_id}/activity?mode=all")

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        data = body["data"]
        dates = [row["date"] for row in data["days"]]
        self.assertIn("2024-01-05", dates)
        self.assertIn("2026-06-11", dates)
        self.assertEqual(data["first_date"], "2024-01-05")
        self.assertEqual(data["last_date"], "2026-06-11")
        self.assertEqual(data["recent_7_days"]["games"], 2)
        self.assertEqual(data["recent_7_days"]["heroes"][0]["champion_id"], 104)
        self.assertEqual(data["recent_7_days"]["heroes"][0]["games"], 2)

    def test_user_recent_matches_returns_lightweight_focus_rows(self) -> None:
        with get_conn(self.db_path) as conn:
            user_id = insert_user(conn, display_name="Main", puuid="puuid-main")
            self.add_game(conn, user_id, game_id=1, game_creation=ms(2026, 6, 9), champion_id=103, champion_name="九尾妖狐", win=1)
            self.add_game(conn, user_id, game_id=2, game_creation=ms(2026, 6, 11), champion_id=104, champion_name="法外狂徒", win=0)

        res = self.client.get(f"/api/users/{user_id}/recent-matches?mode=all&limit=10")

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        items = body["data"]["items"]
        self.assertEqual([x["battle"]["game_id"] for x in items], [2, 1])
        self.assertNotIn("participants", items[0])
        self.assertEqual(items[0]["focus_participant"]["champion_name"], "法外狂徒")
        self.assertEqual(items[0]["focus_participant"]["total_damage"], 30000)

    def test_person_name_groups_multiple_accounts_for_personal_stats(self) -> None:
        with get_conn(self.db_path) as conn:
            a_id = insert_user(conn, display_name="沽酒对卿", puuid="puuid-a", game_name="沽酒对卿", tag_line="86700")
            b_id = insert_user(conn, display_name="DataForwarding", puuid="puuid-b", game_name="DataForwarding", tag_line="57390")
            self.add_game(
                conn,
                a_id,
                game_id=1,
                game_creation=ms(2026, 6, 9),
                champion_id=103,
                champion_name="九尾妖狐",
                win=1,
                puuid="puuid-a",
            )
            self.add_game(
                conn,
                b_id,
                game_id=2,
                game_creation=ms(2026, 6, 11),
                champion_id=104,
                champion_name="法外狂徒",
                win=0,
                puuid="puuid-b",
            )

        for user_id in (a_id, b_id):
            res = self.client.patch(f"/api/users/{user_id}", json={"display_name": "拽爷"})
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.get_json()["ok"])

        stats = self.client.get(f"/api/users/{a_id}/stats?mode=all").get_json()["data"]
        activity = self.client.get(f"/api/users/{a_id}/activity?mode=all").get_json()["data"]
        recent = self.client.get(f"/api/users/{a_id}/recent-matches?mode=all&limit=10").get_json()["data"]
        heroes = self.client.get(f"/api/users/{a_id}/heroes?mode=all&min_games=1").get_json()["data"]

        self.assertEqual(stats["games"], 2)
        self.assertEqual(stats["wins"], 1)
        self.assertEqual(stats["losses"], 1)
        self.assertEqual([row["date"] for row in activity["days"]], ["2026-06-09", "2026-06-11"])
        self.assertEqual([row["battle"]["game_id"] for row in recent["items"]], [2, 1])
        self.assertEqual([row["champion_id"] for row in heroes["heroes"]], [103, 104])


if __name__ == "__main__":
    unittest.main()
