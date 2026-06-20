# -*- coding: utf-8 -*-

from __future__ import annotations

import random
import gc
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import random_draft  # noqa: E402
from db import get_conn, init_db, insert_battle_details_batch, insert_battle_ignore, insert_user  # noqa: E402


def _empty_static_pools() -> dict[str, list[int]]:
    return {lane: [] for lane in random_draft.SR_CANONICAL_LANES}


def _detail_row(
    battle_id: int,
    puuid: str,
    champion_id: int,
    champion_name: str,
    lane: str,
) -> dict[str, object]:
    return {
        "battle_id": battle_id,
        "user_row_id": None,
        "puuid": puuid,
        "summoner_display": puuid,
        "champion_id": champion_id,
        "champion_name": champion_name,
        "team_id": 100,
        "lane_cn": lane,
        "kills": 1,
        "deaths": 1,
        "assists": 1,
        "gold_earned": 1000,
        "cs": 10,
        "win": 1,
        "vision_score": 1,
        "total_damage": 1000,
        "total_player_score": 80,
        "total_score_rank": 1,
        "team_kills": 5,
        "kill_participation": 0.4,
        "is_mvp_approx": 0,
        "stats_json": "{}",
    }


class RandomDraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        self.names = {
            1: "黑暗之女",
            2: "狂战士",
            3: "正义巨像",
            4: "卡牌大师",
            5: "德邦总管",
            6: "无畏战车",
            7: "诡术妖姬",
            8: "猩红收割者",
            9: "远古恐惧",
            10: "正义天使",
            11: "无极剑圣",
            12: "牛头酋长",
            99: "光辉女郎",
        }

    def tearDown(self) -> None:
        gc.collect()
        self.tmp.cleanup()

    def test_static_pool_applies_custom_additions_and_bans(self) -> None:
        static_pools = _empty_static_pools()
        static_pools["上单"] = [1, 2]
        custom = {
            "additions": {"上单": [3, 2]},
            "bans": {"上单": [2]},
        }

        pools = random_draft.build_lane_pools(
            self.db_path,
            source="static",
            champion_names=self.names,
            static_pools=static_pools,
            custom_config=custom,
        )

        self.assertEqual([c["champion_id"] for c in pools["上单"]], [1, 3])
        self.assertEqual(pools["上单"][1]["champion_name"], "正义巨像")

    def test_lane_pools_include_opgg_tier_metadata(self) -> None:
        static_pools = _empty_static_pools()
        static_pools["上单"] = [1]
        stats_path = Path(self.tmp.name) / "opgg_stats.json"
        random_draft.save_opgg_lane_stats(
            {"上单": {"1": {"tier": 2, "rank": 15, "pick_rate": 0.08, "role_rate": 0.72}}},
            path=stats_path,
        )
        old_path = random_draft.DEFAULT_OPGG_STATS_PATH
        try:
            random_draft.DEFAULT_OPGG_STATS_PATH = stats_path
            pools = random_draft.build_lane_pools(
                self.db_path,
                source="static",
                champion_names=self.names,
                static_pools=static_pools,
                custom_config={},
            )
        finally:
            random_draft.DEFAULT_OPGG_STATS_PATH = old_path

        row = pools["上单"][0]
        self.assertEqual(row["tier"], 2)
        self.assertEqual(row["tier_rank"], 15)
        self.assertEqual(row["pick_rate"], 0.08)
        self.assertEqual(row["role_rate"], 0.72)

    def test_history_pool_uses_only_summoner_rift_lane_samples(self) -> None:
        with get_conn(self.db_path) as conn:
            insert_user(conn, display_name="A", puuid="puuid-a")
            b1 = insert_battle_ignore(
                conn,
                {
                    "game_id": 1001,
                    "game_creation": 1,
                    "queue_id": 420,
                    "game_mode": "CLASSIC",
                    "map_id": 11,
                    "game_duration": 1800,
                    "platform_id": "HN1",
                },
            )
            b2 = insert_battle_ignore(
                conn,
                {
                    "game_id": 1002,
                    "game_creation": 2,
                    "queue_id": 450,
                    "game_mode": "ARAM",
                    "map_id": 12,
                    "game_duration": 1200,
                    "platform_id": "HN1",
                },
            )
            assert b1 is not None and b2 is not None
            insert_battle_details_batch(
                conn,
                [
                    _detail_row(b1, "puuid-a", 1, "黑暗之女", "上单"),
                    _detail_row(b2, "puuid-a", 99, "光辉女郎", "上单"),
                ],
            )

        static_pools = _empty_static_pools()
        static_pools[random_draft.SR_CANONICAL_LANES[0]] = [1]

        pools = random_draft.build_lane_pools(
            self.db_path,
            source="history",
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
        )

        self.assertEqual([c["champion_id"] for c in pools["上单"]], [1])
        self.assertEqual(pools["上单"][0]["games"], 1)

    def test_history_pool_filters_champions_outside_static_lane_pool(self) -> None:
        top = random_draft.SR_CANONICAL_LANES[0]
        jungle = random_draft.SR_CANONICAL_LANES[1]
        static_pools = _empty_static_pools()
        static_pools[top] = [6]
        static_pools[jungle] = [11]

        with get_conn(self.db_path) as conn:
            insert_user(conn, display_name="A", puuid="puuid-a")
            b1 = insert_battle_ignore(
                conn,
                {
                    "game_id": 1101,
                    "game_creation": 1,
                    "queue_id": 420,
                    "game_mode": "CLASSIC",
                    "map_id": 11,
                    "game_duration": 1800,
                    "platform_id": "HN1",
                },
            )
            b2 = insert_battle_ignore(
                conn,
                {
                    "game_id": 1102,
                    "game_creation": 2,
                    "queue_id": 420,
                    "game_mode": "CLASSIC",
                    "map_id": 11,
                    "game_duration": 1800,
                    "platform_id": "HN1",
                },
            )
            assert b1 is not None and b2 is not None
            insert_battle_details_batch(
                conn,
                [
                    _detail_row(b1, "puuid-a", 6, "Urgot", jungle),
                    _detail_row(b2, "puuid-a", 11, "Master Yi", jungle),
                ],
            )

        pools = random_draft.build_lane_pools(
            self.db_path,
            source="history",
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
        )

        self.assertEqual([c["champion_id"] for c in pools[jungle]], [11])

    def test_build_lane_pools_from_opgg_summary_uses_pick_rate_thresholds(self) -> None:
        payload = {
            "data": [
                {
                    "id": 86,
                    "positions": [
                        {"name": "TOP", "stats": {"pick_rate": 0.08, "role_rate": 0.93}},
                        {"name": "JUNGLE", "stats": {"pick_rate": 0.0001, "role_rate": 0.01}},
                    ],
                },
                {
                    "id": 910,
                    "positions": [
                        {"name": "SUPPORT", "stats": {"pick_rate": 0.012, "role_rate": 0.62}},
                        {"name": "MID", "stats": {"pick_rate": 0.009, "role_rate": 0.32}},
                    ],
                },
                {
                    "id": 45,
                    "positions": [
                        {"name": "ADC", "stats": {"pick_rate": 0.002, "role_rate": 0.14}},
                    ],
                },
            ],
            "meta": {"version": "16.11"},
        }

        pools = random_draft.build_static_lane_pools_from_opgg_summary(
            payload,
            min_pick_rate=0.001,
            min_role_rate=0.10,
        )

        self.assertEqual(pools["上单"], [86])
        self.assertEqual(pools["打野"], [])
        self.assertEqual(pools["中单"], [910])
        self.assertEqual(pools["射手"], [45])
        self.assertEqual(pools["辅助"], [910])

    def test_roll_assigns_unique_lanes_and_three_champions_per_player(self) -> None:
        with get_conn(self.db_path) as conn:
            for i in range(1, 6):
                insert_user(conn, display_name=f"P{i}", puuid=f"puuid-{i}")
        static_pools = {
            "上单": [1, 2, 3],
            "打野": [4, 5, 6],
            "中单": [7, 8, 9],
            "射手": [10, 11, 12],
            "辅助": [1, 4, 7],
        }

        result = random_draft.roll_random_draft(
            self.db_path,
            source="static",
            player_ids=[1, 2, 3, 4, 5],
            pick_count=3,
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
            rng=random.Random(7),
        )

        self.assertEqual(len(result["assignments"]), 5)
        self.assertEqual({a["lane"] for a in result["assignments"]}, set(random_draft.SR_CANONICAL_LANES))
        for assignment in result["assignments"]:
            picks = assignment["champions"]
            self.assertEqual(len(picks), 3)
            self.assertEqual(len({c["champion_id"] for c in picks}), 3)

    def test_roll_returns_short_pool_note_when_lane_has_fewer_than_pick_count(self) -> None:
        with get_conn(self.db_path) as conn:
            for i in range(1, 6):
                insert_user(conn, display_name=f"P{i}", puuid=f"puuid-{i}")
        static_pools = {lane: [1] for lane in random_draft.SR_CANONICAL_LANES}

        result = random_draft.roll_random_draft(
            self.db_path,
            source="static",
            player_ids=[1, 2, 3, 4, 5],
            pick_count=3,
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
            rng=random.Random(1),
        )

        self.assertTrue(result["notes"])
        self.assertTrue(all(len(a["champions"]) == 1 for a in result["assignments"]))

    def test_handicap_mode_gives_recent_best_player_weaker_champions(self) -> None:
        with get_conn(self.db_path) as conn:
            insert_user(conn, display_name="ZCarry", puuid="puuid-carry")
            insert_user(conn, display_name="AFeeder", puuid="puuid-feeder")
            battle_id = insert_battle_ignore(
                conn,
                {
                    "game_id": 1201,
                    "game_creation": 10,
                    "queue_id": 420,
                    "game_mode": "CLASSIC",
                    "map_id": 11,
                    "game_duration": 1800,
                    "platform_id": "HN1",
                },
            )
            assert battle_id is not None
            carry = _detail_row(battle_id, "puuid-carry", 1, "黑暗之女", "中单")
            carry["user_row_id"] = 1
            carry["total_player_score"] = 100
            feeder = _detail_row(battle_id, "puuid-feeder", 2, "狂战士", "上单")
            feeder["user_row_id"] = 2
            feeder["total_player_score"] = 20
            insert_battle_details_batch(conn, [carry, feeder])

        static_pools = {lane: [1, 2, 3, 4, 5, 6] for lane in random_draft.SR_CANONICAL_LANES}
        opgg_stats = {
            lane: {
                "1": {"tier": 1, "rank": 1},
                "2": {"tier": 1, "rank": 2},
                "3": {"tier": 2, "rank": 3},
                "4": {"tier": 4, "rank": 4},
                "5": {"tier": 5, "rank": 5},
                "6": {"tier": 5, "rank": 6},
            }
            for lane in random_draft.SR_CANONICAL_LANES
        }

        result = random_draft.roll_random_draft(
            self.db_path,
            source="static",
            player_ids=[1, 2],
            pick_count=3,
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
            draft_mode="handicap",
            opgg_lane_stats=opgg_stats,
            rng=random.Random(3),
        )

        carry_assignment = next(a for a in result["assignments"] if a["display_name"] == "ZCarry")
        self.assertEqual({c["champion_id"] for c in carry_assignment["champions"]}, {4, 5, 6})
        self.assertTrue(any("Carry" in note and "弱英雄" in note for note in result["notes"]))

    def test_handicap_mode_uses_local_score_when_official_score_is_zero(self) -> None:
        with get_conn(self.db_path) as conn:
            insert_user(conn, display_name="Carry", puuid="puuid-carry")
            insert_user(conn, display_name="Feeder", puuid="puuid-feeder")
            battle_id = insert_battle_ignore(
                conn,
                {
                    "game_id": 1202,
                    "game_creation": 20,
                    "queue_id": 420,
                    "game_mode": "CLASSIC",
                    "map_id": 11,
                    "game_duration": 1800,
                    "platform_id": "HN1",
                },
            )
            assert battle_id is not None
            carry = _detail_row(battle_id, "puuid-carry", 1, "黑暗之女", "中单")
            carry.update(
                {
                    "user_row_id": 1,
                    "kills": 15,
                    "deaths": 1,
                    "assists": 8,
                    "total_damage": 32000,
                    "gold_earned": 16000,
                    "cs": 220,
                    "vision_score": 30,
                    "kill_participation": 0.72,
                    "win": 1,
                    "total_player_score": 0,
                    "total_score_rank": None,
                }
            )
            feeder = _detail_row(battle_id, "puuid-feeder", 2, "狂战士", "上单")
            feeder.update(
                {
                    "user_row_id": 2,
                    "kills": 0,
                    "deaths": 10,
                    "assists": 2,
                    "total_damage": 6000,
                    "gold_earned": 7500,
                    "cs": 90,
                    "vision_score": 4,
                    "kill_participation": 0.12,
                    "win": 0,
                    "total_player_score": 0,
                    "total_score_rank": None,
                }
            )
            insert_battle_details_batch(conn, [carry, feeder])

        static_pools = {lane: [1, 2, 3, 4, 5, 6] for lane in random_draft.SR_CANONICAL_LANES}
        opgg_stats = {
            lane: {
                "1": {"tier": 1, "rank": 1},
                "2": {"tier": 1, "rank": 2},
                "3": {"tier": 2, "rank": 3},
                "4": {"tier": 4, "rank": 4},
                "5": {"tier": 5, "rank": 5},
                "6": {"tier": 5, "rank": 6},
            }
            for lane in random_draft.SR_CANONICAL_LANES
        }

        result = random_draft.roll_random_draft(
            self.db_path,
            source="static",
            player_ids=[1, 2],
            pick_count=3,
            champion_names=self.names,
            static_pools=static_pools,
            custom_config={},
            draft_mode="handicap",
            opgg_lane_stats=opgg_stats,
            rng=random.Random(3),
        )

        carry_assignment = next(a for a in result["assignments"] if a["display_name"] == "Carry")
        self.assertEqual(carry_assignment["handicap"]["performance_rank"], 0)
        self.assertEqual({c["champion_id"] for c in carry_assignment["champions"]}, {4, 5, 6})
        self.assertTrue(any("本地表现分" in note for note in result["notes"]))


if __name__ == "__main__":
    unittest.main()
