# -*- coding: utf-8 -*-

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import qq_bot  # noqa: E402


class FakeMessage:
    def __init__(
        self,
        content: str = "@bot 最近胜率",
        group_openid: str | None = "group-1",
        user_openid: str = "user-openid-1",
    ) -> None:
        self.content = content
        self.group_openid = group_openid
        self.id = "msg-1"
        self.author = SimpleNamespace(id="user-1", user_openid=user_openid)
        self.replies: list[str] = []

    async def reply(self, *, content: str) -> None:
        self.replies.append(content)


class FakeC2CApi:
    def __init__(self, *, fail_markdown: bool = False) -> None:
        self.messages: list[dict[str, object]] = []
        self.fail_markdown = fail_markdown

    async def post_c2c_message(self, **kwargs) -> None:
        if kwargs.get("msg_type") == 2 and self.fail_markdown:
            raise RuntimeError("markdown denied")
        self.messages.append(kwargs)


class QQBotUnitTests(unittest.TestCase):
    def test_clean_group_at_text_strips_mentions_and_spaces(self) -> None:
        self.assertEqual(qq_bot.clean_group_at_text("@机器人　昨晚谁最坑？"), "昨晚谁最坑？")
        self.assertEqual(qq_bot.clean_group_at_text("<@!123>   最近胜率", robot_id="123"), "最近胜率")
        self.assertEqual(qq_bot.clean_group_at_text("  　 只看大乱斗 "), "只看大乱斗")

    def test_group_allowlist(self) -> None:
        self.assertTrue(qq_bot.is_group_allowed("g1", ()))
        self.assertTrue(qq_bot.is_group_allowed("g1", ("g1", "g2")))
        self.assertFalse(qq_bot.is_group_allowed("g3", ("g1", "g2")))

    def test_user_allowlist(self) -> None:
        self.assertTrue(qq_bot.is_user_allowed("u1", ()))
        self.assertTrue(qq_bot.is_user_allowed("u1", ("u1", "u2")))
        self.assertFalse(qq_bot.is_user_allowed("u3", ("u1", "u2")))

    def test_context_trim_keeps_recent_turns(self) -> None:
        messages = []
        for i in range(5):
            messages.append({"role": "user", "content": f"u{i}"})
            messages.append({"role": "assistant", "content": f"a{i}"})
        trimmed = qq_bot.trim_context_messages(messages, 3)
        self.assertEqual([m["content"] for m in trimmed], ["u2", "a2", "u3", "a3", "u4", "a4"])

    def test_reply_split_truncates_after_two_chunks(self) -> None:
        chunks = qq_bot.split_reply_text("x" * 25, max_chars=10, max_chunks=2)
        self.assertEqual(len(chunks), 2)
        self.assertLessEqual(max(len(c) for c in chunks), 10)
        self.assertTrue(chunks[-1].endswith("已截断)"))

    def test_markdown_to_qq_text_flattens_tables_and_marks(self) -> None:
        raw = """**user_id=2 —— 马维艺**

| 指标 | 数值 |
|------|------|
| 总场次 | **1,899** 场 |
| 胜率 | **51.76%** |

> 提示：数据可能不完整。

- **英雄池**：看看常用英雄
"""
        text = qq_bot.markdown_to_qq_text(raw)
        self.assertIn("user_id=2 —— 马维艺", text)
        self.assertIn("总场次：1,899 场", text)
        self.assertIn("胜率：51.76%", text)
        self.assertIn("提示：数据可能不完整。", text)
        self.assertIn("- 英雄池：看看常用英雄", text)
        self.assertNotIn("**", text)
        self.assertNotIn("|------|", text)

    def test_markdown_to_qq_markdown_rewrites_tables_but_keeps_marks(self) -> None:
        raw = """**user_id=2 —— 马维艺**

| 指标 | 数值 |
|------|------|
| 总场次 | **1,899** 场 |
| 胜率 | **51.76%** |
"""
        text = qq_bot.markdown_to_qq_markdown(raw)
        self.assertIn("**user_id=2 —— 马维艺**", text)
        self.assertIn("- **总场次**：**1,899** 场", text)
        self.assertIn("- **胜率**：**51.76%**", text)
        self.assertNotIn("|------|", text)

    def test_fake_group_handler_calls_llm_and_replies(self) -> None:
        calls: list[list[dict[str, str]]] = []

        def fake_llm(messages, **kwargs):
            calls.append(messages)
            self.assertIn("http_get", kwargs)
            return {"ok": True, "answer": "最近胜率最高的是 A。"}

        client = qq_bot.LolStatsQQBotClient(
            flask_app=object(),
            config=qq_bot.QQBotConfig(enabled=True, context_turns=6),
            llm_runner=fake_llm,
            http_get_factory=lambda app: (lambda url: (200, "{}")),
        )
        client._robot_for_tests = SimpleNamespace(id="bot-id", name="bot")
        message = FakeMessage("@bot 最近胜率")

        asyncio.run(client.handle_group_at_message(message))

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-1], {"role": "user", "content": "最近胜率"})
        self.assertEqual(message.replies, ["最近胜率最高的是 A。"])

    def test_fake_private_handler_calls_llm_and_replies(self) -> None:
        calls: list[list[dict[str, str]]] = []

        def fake_llm(messages, **kwargs):
            calls.append(messages)
            self.assertIn("http_get", kwargs)
            return {"ok": True, "answer": "最近胜率最高的是 A。"}

        client = qq_bot.LolStatsQQBotClient(
            flask_app=object(),
            config=qq_bot.QQBotConfig(enabled=True, context_turns=6),
            llm_runner=fake_llm,
            http_get_factory=lambda app: (lambda url: (200, "{}")),
        )
        client._robot_for_tests = SimpleNamespace(id="bot-id", name="bot")
        message = FakeMessage("最近胜率", group_openid=None)

        asyncio.run(client.handle_private_message(message))

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-1], {"role": "user", "content": "最近胜率"})
        self.assertEqual(message.replies, ["最近胜率最高的是 A。"])

    def test_c2c_event_replies_with_c2c_api(self) -> None:
        def fake_llm(messages, **kwargs):
            return {"ok": True, "answer": "**私聊收到。**\n\n| 指标 | 数值 |\n|---|---|\n| 胜率 | **51%** |"}

        client = qq_bot.LolStatsQQBotClient(
            flask_app=object(),
            config=qq_bot.QQBotConfig(enabled=True, context_turns=6),
            llm_runner=fake_llm,
            http_get_factory=lambda app: (lambda url: (200, "{}")),
        )
        api = FakeC2CApi()
        message = FakeMessage("最近胜率", group_openid=None, user_openid="u-openid")
        message._api = api

        asyncio.run(client.on_c2c_message_create(message))

        self.assertEqual(message.replies, [])
        self.assertEqual(api.messages[0]["openid"], "u-openid")
        self.assertEqual(api.messages[0]["msg_type"], 2)
        self.assertEqual(api.messages[0]["markdown"], {"content": "**私聊收到。**\n\n- **胜率**：**51%**"})
        self.assertNotIn("content", api.messages[0])

    def test_c2c_markdown_failure_falls_back_to_plain_text(self) -> None:
        def fake_llm(messages, **kwargs):
            return {"ok": True, "answer": "**私聊收到。**"}

        client = qq_bot.LolStatsQQBotClient(
            flask_app=object(),
            config=qq_bot.QQBotConfig(enabled=True, context_turns=6),
            llm_runner=fake_llm,
            http_get_factory=lambda app: (lambda url: (200, "{}")),
        )
        api = FakeC2CApi(fail_markdown=True)
        message = FakeMessage("最近胜率", group_openid=None, user_openid="u-openid")
        message._api = api

        asyncio.run(client.on_c2c_message_create(message))

        self.assertEqual(len(api.messages), 1)
        self.assertEqual(api.messages[0]["msg_type"], 0)
        self.assertEqual(api.messages[0]["content"], "私聊收到。")

    def test_status_does_not_leak_secret(self) -> None:
        status = qq_bot.qq_bot_status(
            {
                "qq_bot": {
                    "enabled": True,
                    "app_id": "appid",
                    "app_secret": "top-secret",
                    "group_allowlist": ["group-1"],
                }
            }
        )
        body = json.dumps(status, ensure_ascii=False)
        self.assertNotIn("top-secret", body)
        self.assertNotIn("app_secret", body)
        self.assertTrue(status["configured"])


class QQBotFlaskIntegrationTests(unittest.TestCase):
    def test_flask_status_route_and_tool_getter(self) -> None:
        import app as backend_app  # noqa: E402
        from llm_tools import flask_test_client_getter  # noqa: E402

        client = backend_app.app.test_client()
        status_resp = client.get("/api/qq-bot/status")
        self.assertEqual(status_resp.status_code, 200)
        body = status_resp.get_data(as_text=True)
        self.assertNotIn("app_secret", body)

        http_get = flask_test_client_getter(backend_app.app)
        status_code, text = http_get("http://127.0.0.1:5050/api/users")
        self.assertEqual(status_code, 200)
        self.assertIn('"ok"', text)


if __name__ == "__main__":
    unittest.main()
