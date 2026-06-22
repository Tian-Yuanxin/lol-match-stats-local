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
from db import init_db  # noqa: E402


class SavedNightReportApiTests(unittest.TestCase):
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

    def _report_payload(self) -> dict:
        return {
            "schema_version": 1,
            "hero": {"title": "今晚报告", "subtitle": "三局两胜"},
            "summary_metrics": [{"label": "总场次", "value": "3", "caption": "今晚样本"}],
            "timeline": [{"time": "21:10", "title": "第一局", "body": "开场很热闹"}],
            "awards": [{"title": "MVP", "winner": "Alice", "reason": "稳定发挥"}],
            "player_spotlights": [{"player": "Bob", "title": "节奏点", "body": "到处都有他"}],
            "closing": {"title": "收工", "body": "明天继续"},
            "evidence": [
                {
                    "anchor_key": "timeline:0",
                    "label": "战绩",
                    "value": "21:10 第一局",
                    "detail": "来自 stats_battles_rich",
                    "source": "stats_battles_rich",
                }
            ],
        }

    def test_save_list_and_read_night_report(self) -> None:
        res = self.client.post(
            "/api/night-reports",
            json={
                "title": "周五五黑报告",
                "report": self._report_payload(),
                "query": {"mode": "sr_like", "game_creation_from": 1710000000000},
                "raw_answer": "{\"schema_version\":1}",
            },
            headers={"X-Lol-Stats-User": "Alice"},
        )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        saved = body["data"]["report"]
        self.assertGreater(saved["id"], 0)
        self.assertEqual(saved["title"], "周五五黑报告")
        self.assertEqual(saved["creator"], "Alice")
        self.assertEqual(saved["data"]["hero"]["title"], "今晚报告")
        self.assertEqual(saved["query"]["mode"], "sr_like")
        self.assertEqual(saved["comments"], [])

        list_res = self.client.get("/api/night-reports?limit=10")
        self.assertEqual(list_res.status_code, 200)
        rows = list_res.get_json()["data"]["reports"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], saved["id"])
        self.assertEqual(rows[0]["title"], "周五五黑报告")
        self.assertEqual(rows[0]["creator"], "Alice")
        self.assertNotIn("data", rows[0])

        detail_res = self.client.get(f"/api/night-reports/{saved['id']}")
        self.assertEqual(detail_res.status_code, 200)
        detail = detail_res.get_json()["data"]["report"]
        self.assertEqual(detail["id"], saved["id"])
        self.assertEqual(detail["data"]["timeline"][0]["title"], "第一局")
        self.assertEqual(detail["data"]["evidence"][0]["anchor_key"], "timeline:0")

    def test_add_comment_to_night_report_anchor(self) -> None:
        create_res = self.client.post(
            "/api/night-reports",
            json={"title": "今晚报告", "report": self._report_payload()},
            headers={"X-Lol-Stats-User": "Alice"},
        )
        report_id = create_res.get_json()["data"]["report"]["id"]

        comment_res = self.client.post(
            f"/api/night-reports/{report_id}/comments",
            json={
                "anchor_key": "timeline:0",
                "anchor_label": "第一局",
                "body": "这波贴到名场面上。",
            },
            headers={"X-Lol-Stats-User": "Bob"},
        )

        self.assertEqual(comment_res.status_code, 200)
        comment_body = comment_res.get_json()
        self.assertTrue(comment_body["ok"])
        comment = comment_body["data"]["comment"]
        self.assertEqual(comment["actor"], "Bob")
        self.assertEqual(comment["anchor_key"], "timeline:0")
        self.assertEqual(comment["anchor_label"], "第一局")
        self.assertEqual(comment["body"], "这波贴到名场面上。")

        detail_res = self.client.get(f"/api/night-reports/{report_id}")
        detail = detail_res.get_json()["data"]["report"]
        self.assertEqual(len(detail["comments"]), 1)
        self.assertEqual(detail["comments"][0]["body"], "这波贴到名场面上。")

    def test_comment_requires_existing_report_and_non_empty_body(self) -> None:
        empty_res = self.client.post(
            "/api/night-reports/999/comments",
            json={"anchor_key": "hero", "body": "   "},
            headers={"X-Lol-Stats-User": "Bob"},
        )
        self.assertEqual(empty_res.status_code, 400)
        self.assertEqual(empty_res.get_json()["code"], "validation")

        missing_res = self.client.post(
            "/api/night-reports/999/comments",
            json={"anchor_key": "hero", "body": "还没保存就评论"},
            headers={"X-Lol-Stats-User": "Bob"},
        )
        self.assertEqual(missing_res.status_code, 404)
        self.assertEqual(missing_res.get_json()["code"], "not_found")

    def test_share_saved_report_and_read_public_snapshot(self) -> None:
        create_res = self.client.post(
            "/api/night-reports",
            json={"title": "Friday report", "report": self._report_payload()},
            headers={"X-Lol-Stats-User": "Alice"},
        )
        report_id = create_res.get_json()["data"]["report"]["id"]
        self.client.post(
            f"/api/night-reports/{report_id}/comments",
            json={"anchor_key": "hero", "anchor_label": "Hero", "body": "Nice recap"},
            headers={"X-Lol-Stats-User": "Bob"},
        )

        share_res = self.client.post(f"/api/night-reports/{report_id}/share")
        self.assertEqual(share_res.status_code, 200)
        share = share_res.get_json()["data"]
        self.assertTrue(share["share_token"])
        self.assertEqual(share["share_path"], f"/night-report/share/{share['share_token']}")

        second_share_res = self.client.post(f"/api/night-reports/{report_id}/share")
        self.assertEqual(second_share_res.status_code, 200)
        self.assertEqual(second_share_res.get_json()["data"]["share_token"], share["share_token"])

        public_res = self.client.get(f"/api/night-reports/share/{share['share_token']}")
        self.assertEqual(public_res.status_code, 200)
        public_report = public_res.get_json()["data"]["report"]
        self.assertEqual(public_report["id"], report_id)
        self.assertEqual(public_report["share_token"], share["share_token"])
        self.assertEqual(public_report["comments"][0]["body"], "Nice recap")

    def test_share_requires_existing_report(self) -> None:
        share_res = self.client.post("/api/night-reports/999/share")
        self.assertEqual(share_res.status_code, 404)
        self.assertEqual(share_res.get_json()["code"], "not_found")

        public_res = self.client.get("/api/night-reports/share/not-a-token")
        self.assertEqual(public_res.status_code, 404)
        self.assertEqual(public_res.get_json()["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
