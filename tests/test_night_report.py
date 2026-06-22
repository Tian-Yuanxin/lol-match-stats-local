# -*- coding: utf-8 -*-

from __future__ import annotations

import gc
import json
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


class NightReportApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        self.orig_db_path = backend_app.DB_PATH
        self.orig_runner = backend_app.run_llm_chat_turns
        backend_app.DB_PATH = self.db_path
        self.client = backend_app.app.test_client()

    def tearDown(self) -> None:
        backend_app.DB_PATH = self.orig_db_path
        backend_app.run_llm_chat_turns = self.orig_runner
        self.client = None
        gc.collect()
        self.tmp.cleanup()

    def test_night_report_returns_structured_json_data(self) -> None:
        report = {
            "schema_version": 1,
            "hero": {"title": "今晚峡谷年报", "subtitle": "三局两胜", "kicker": "Tonight"},
            "summary_metrics": [{"label": "对局", "value": "3", "caption": "今晚样本"}],
            "timeline": [{"time": "21:10", "title": "第一局开场", "body": "上来就赢。"}],
            "awards": [{"title": "稳健担当", "winner": "Alice", "reason": "少送多做事"}],
            "player_spotlights": [{"player": "Bob", "title": "节奏发动机", "body": "到处都有他。"}],
            "closing": {"title": "今晚收工", "body": "明天继续。"},
            "evidence": [
                {
                    "anchor_key": "award:0",
                    "label": "KDA",
                    "value": "8/2/10",
                    "detail": "来自 stats_battles_rich",
                    "source": "stats_battles_rich",
                }
            ],
        }
        calls = []

        def fake_runner(messages, **kwargs):
            calls.append({"messages": messages, "kwargs": kwargs})
            return {
                "ok": True,
                "answer": json.dumps(report, ensure_ascii=False),
                "context_messages": [],
                "debug_rounds": [{"round": 0}],
            }

        backend_app.run_llm_chat_turns = fake_runner

        res = self.client.post(
            "/api/llm/night-report",
            json={
                "time_range_override": {
                    "game_creation_from": 1710000000000,
                    "game_creation_to": 1710007200000,
                    "mode": "sr_like",
                },
                "tone": "light_roast",
                "debug": True,
            },
        )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["data"]["schema_version"], 1)
        self.assertEqual(body["data"]["hero"]["title"], "今晚峡谷年报")
        self.assertEqual(body["data"]["evidence"][0]["anchor_key"], "award:0")
        self.assertEqual(body["debug_rounds"], [{"round": 0}])
        self.assertEqual(calls[0]["kwargs"]["time_range_override"]["mode"], "sr_like")
        system_prompt = calls[0]["kwargs"]["system_prompt"]
        self.assertIn("今晚报告", system_prompt)
        self.assertIn("KIWI", system_prompt)
        self.assertIn("海克斯大乱斗", system_prompt)
        self.assertIn("CHERRY", system_prompt)

    def test_night_report_returns_raw_answer_when_llm_does_not_emit_json(self) -> None:
        def fake_runner(_messages, **_kwargs):
            return {"ok": True, "answer": "这里不是 JSON", "context_messages": []}

        backend_app.run_llm_chat_turns = fake_runner

        res = self.client.post("/api/llm/night-report", json={"time_range_override": {}})

        self.assertEqual(res.status_code, 502)
        body = res.get_json()
        self.assertFalse(body["ok"])
        self.assertEqual(body["code"], "llm_json")
        self.assertEqual(body["raw_answer"], "这里不是 JSON")

    def test_night_report_preserves_llm_configuration_error(self) -> None:
        def fake_runner(_messages, **_kwargs):
            return {"ok": False, "error": "未配置 LLM API_KEY", "answer": ""}

        backend_app.run_llm_chat_turns = fake_runner

        res = self.client.post("/api/llm/night-report", json={"time_range_override": {}})

        self.assertEqual(res.status_code, 503)
        body = res.get_json()
        self.assertFalse(body["ok"])
        self.assertEqual(body["code"], "llm_config")
        self.assertIn("API_KEY", body["error"])


if __name__ == "__main__":
    unittest.main()
