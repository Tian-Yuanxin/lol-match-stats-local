# -*- coding: utf-8 -*-
"""QQ bot adapter for the existing LOL stats LLM chat pipeline."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import requests

from llm_chat import LlmUpstreamError, run_llm_chat_turns
from llm_tools import flask_test_client_getter

try:  # qq-botpy is optional until qq_bot.enabled=true.
    import botpy
except ImportError:  # pragma: no cover - depends on optional runtime dependency
    botpy = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

_BotBase = botpy.Client if botpy is not None else object
_ANGLE_MENTION_RE = re.compile(r"^<@!?[^>]+>\s*")
_BARE_AT_WITH_SPACE_RE = re.compile(r"^@[^ \t\r\n\u3000]+[ \t\r\n\u3000]+")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")


@dataclass(frozen=True)
class QQBotConfig:
    enabled: bool = False
    app_id: str = ""
    app_secret: str = ""
    sandbox: bool = True
    user_allowlist: tuple[str, ...] = field(default_factory=tuple)
    group_allowlist: tuple[str, ...] = field(default_factory=tuple)
    context_turns: int = 6
    reply_max_chars: int = 1500
    max_concurrent_requests: int = 2

    @property
    def configured(self) -> bool:
        return bool(self.app_id and self.app_secret)


_runtime_lock = threading.RLock()
_runtime: dict[str, Any] = {
    "thread": None,
    "client": None,
    "last_error": "",
    "last_event_at": None,
    "last_event_type": "",
    "last_reply_error": "",
    "private_message_count": 0,
    "group_message_count": 0,
    "started_at": None,
    "stopped_at": None,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _boolish(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on", "y")


def _int_range(value: Any, default: int, *, lo: int, hi: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(lo, min(parsed, hi))


def _string_list(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            out.append(text)
    return tuple(out)


def load_qq_bot_config(settings: dict[str, Any] | None) -> QQBotConfig:
    raw = (settings or {}).get("qq_bot")
    cfg = raw if isinstance(raw, dict) else {}

    enabled = _boolish(cfg.get("enabled"), False)
    env_enabled = os.environ.get("QQBOT_ENABLED")
    if env_enabled is not None:
        enabled = _boolish(env_enabled, enabled)

    app_id = str(os.environ.get("QQBOT_APP_ID") or cfg.get("app_id") or "").strip()
    app_secret = str(os.environ.get("QQBOT_APP_SECRET") or cfg.get("app_secret") or "").strip()

    return QQBotConfig(
        enabled=enabled,
        app_id=app_id,
        app_secret=app_secret,
        sandbox=_boolish(cfg.get("sandbox"), True),
        user_allowlist=_string_list(cfg.get("user_allowlist")),
        group_allowlist=_string_list(cfg.get("group_allowlist")),
        context_turns=_int_range(cfg.get("context_turns"), 6, lo=1, hi=20),
        reply_max_chars=_int_range(cfg.get("reply_max_chars"), 1500, lo=200, hi=4000),
        max_concurrent_requests=_int_range(cfg.get("max_concurrent_requests"), 2, lo=1, hi=8),
    )


def is_group_allowed(group_openid: str | None, allowlist: tuple[str, ...] | list[str]) -> bool:
    allowed = {str(x).strip() for x in allowlist if str(x).strip()}
    if not allowed:
        return True
    return bool(group_openid and str(group_openid).strip() in allowed)


def is_user_allowed(user_openid: str | None, allowlist: tuple[str, ...] | list[str]) -> bool:
    allowed = {str(x).strip() for x in allowlist if str(x).strip()}
    if not allowed:
        return True
    return bool(user_openid and str(user_openid).strip() in allowed)


def clean_group_at_text(content: Any, *, robot_name: str | None = None, robot_id: str | None = None) -> str:
    text = str(content or "").replace("\u3000", " ").replace("\u00a0", " ").strip()
    robot_name = (robot_name or "").strip()
    robot_id = (robot_id or "").strip()

    for _ in range(8):
        before = text
        if robot_id:
            text = re.sub(rf"^<@!?{re.escape(robot_id)}>\s*", "", text).strip()
        if robot_name:
            for prefix in (f"@{robot_name}", robot_name):
                if text.startswith(prefix):
                    text = text[len(prefix) :].strip()
        text = _ANGLE_MENTION_RE.sub("", text).strip()
        text = _BARE_AT_WITH_SPACE_RE.sub("", text).strip()
        if text == before:
            break
    return text


def clean_private_text(content: Any) -> str:
    return clean_group_at_text(content)


def trim_context_messages(messages: list[dict[str, str]], context_turns: int) -> list[dict[str, str]]:
    max_messages = max(1, int(context_turns)) * 2
    cleaned = [
        {"role": m["role"], "content": m["content"]}
        for m in messages
        if isinstance(m, dict)
        and m.get("role") in ("user", "assistant")
        and str(m.get("content") or "").strip()
    ]
    return cleaned[-max_messages:]


def split_reply_text(text: Any, *, max_chars: int = 1500, max_chunks: int = 2) -> list[str]:
    content = str(text or "").strip() or "查询完成，但没有生成可发送的回复。"
    max_chars = max(1, int(max_chars))
    max_chunks = max(1, int(max_chunks))
    hard_limit = max_chars * max_chunks
    marker = "\n...(已截断)"
    if len(content) > hard_limit:
        content = content[: max(0, hard_limit - len(marker))] + marker
    return [content[i : i + max_chars] for i in range(0, len(content), max_chars)][:max_chunks]


def _strip_inline_markdown(text: str) -> str:
    out = text
    out = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1（\2）", out)
    out = re.sub(r"(\*\*|__)(.*?)\1", r"\2", out)
    out = re.sub(r"(\*|_)(.*?)\1", r"\2", out)
    out = re.sub(r"`([^`]+)`", r"\1", out)
    out = out.replace("\\|", "|")
    return out.strip()


def _parse_markdown_table_row(line: str, *, strip_inline: bool = True) -> list[str] | None:
    stripped = line.strip()
    if "|" not in stripped or _TABLE_SEPARATOR_RE.match(stripped):
        return None
    if not stripped.startswith("|") and not stripped.endswith("|"):
        return None
    if strip_inline:
        cells = [_strip_inline_markdown(c) for c in stripped.strip("|").split("|")]
    else:
        cells = [c.strip() for c in stripped.strip("|").split("|")]
    cells = [c for c in cells if c]
    return cells or None


def markdown_to_qq_markdown(text: Any) -> str:
    """Keep Markdown rendering but rewrite tables into QQ-friendly lists."""
    lines = str(text or "").splitlines()
    out: list[str] = []
    in_code = False
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code = not in_code
            out.append(line)
            i += 1
            continue

        if not in_code and i + 1 < len(lines) and _parse_markdown_table_row(line, strip_inline=False):
            if _TABLE_SEPARATOR_RE.match(lines[i + 1].strip()):
                i += 2
                continue

        if not in_code and _TABLE_SEPARATOR_RE.match(stripped):
            i += 1
            continue

        if not in_code:
            table_cells = _parse_markdown_table_row(line, strip_inline=False)
            if table_cells:
                if len(table_cells) == 2:
                    key = _strip_inline_markdown(table_cells[0])
                    out.append(f"- **{key}**：{table_cells[1]}")
                else:
                    out.append("- " + " / ".join(table_cells))
                i += 1
                continue

        out.append(line)
        i += 1

    cleaned = "\n".join(out)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned or "查询完成，但没有生成可发送的回复。"


def markdown_to_qq_text(text: Any) -> str:
    """Convert common Markdown into readable plain text for QQ text messages."""
    lines = str(text or "").splitlines()
    out: list[str] = []
    in_code = False
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code = not in_code
            i += 1
            continue

        if not in_code and i + 1 < len(lines) and _parse_markdown_table_row(line):
            if _TABLE_SEPARATOR_RE.match(lines[i + 1].strip()):
                i += 2
                continue

        if not in_code and _TABLE_SEPARATOR_RE.match(stripped):
            i += 1
            continue

        if not in_code:
            table_cells = _parse_markdown_table_row(line)
            if table_cells:
                if len(table_cells) == 2:
                    out.append(f"{table_cells[0]}：{table_cells[1]}")
                else:
                    out.append(" / ".join(table_cells))
                i += 1
                continue

            if re.fullmatch(r"[-*_]{3,}", stripped):
                if out and out[-1] != "":
                    out.append("")
                i += 1
                continue

            line = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
            line = re.sub(r"^\s{0,3}>\s?", "", line)
            line = re.sub(r"^\s*[-*+]\s+", "- ", line)
            line = re.sub(r"^\s*\d+\.\s+", lambda m: m.group(0).lstrip(), line)
            line = _strip_inline_markdown(line)

        out.append(line)
        i += 1

    cleaned = "\n".join(out)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned or "查询完成，但没有生成可发送的回复。"


def _redact_sensitive_text(text: Any, config: QQBotConfig) -> str:
    out = str(text or "")
    for secret in (config.app_secret, os.environ.get("QQBOT_APP_SECRET") or ""):
        secret = str(secret or "").strip()
        if secret:
            out = out.replace(secret, "***")
    return out


def _record_event(event_type: str) -> None:
    with _runtime_lock:
        _runtime["last_event_at"] = _now_iso()
        _runtime["last_event_type"] = event_type
        if event_type == "private":
            _runtime["private_message_count"] = int(_runtime.get("private_message_count") or 0) + 1
        elif event_type == "group":
            _runtime["group_message_count"] = int(_runtime.get("group_message_count") or 0) + 1


def _record_reply_error(error: BaseException) -> None:
    with _runtime_lock:
        _runtime["last_reply_error"] = str(error)


def _message_group_key(message: Any) -> str:
    for attr in ("group_openid", "group_id", "guild_id", "channel_id"):
        value = getattr(message, attr, None)
        if value:
            return str(value)
    return "unknown"


def _message_user_key(message: Any) -> str:
    author = getattr(message, "author", None)
    for source in (author, message):
        if source is None:
            continue
        for attr in ("user_openid", "openid", "id", "member_openid", "union_openid"):
            value = getattr(source, attr, None)
            if value:
                return str(value)
    return "unknown"


def _robot_identity_values(robot: Any) -> set[str]:
    values: set[str] = set()
    for attr in ("id", "openid", "union_openid", "username", "name"):
        value = getattr(robot, attr, None)
        if value:
            values.add(str(value))
    return values


def _message_author_values(message: Any) -> set[str]:
    values: set[str] = set()
    author = getattr(message, "author", None)
    for source in (message, author):
        if source is None:
            continue
        for attr in ("id", "openid", "union_openid", "member_openid", "user_openid"):
            value = getattr(source, attr, None)
            if value:
                values.add(str(value))
    return values


def _is_self_message(message: Any, robot: Any) -> bool:
    robot_values = _robot_identity_values(robot)
    return bool(robot_values and robot_values.intersection(_message_author_values(message)))


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def send_qq_reply(
    message: Any,
    content: str,
    *,
    client_api: Any = None,
    markdown_content: str | None = None,
) -> None:
    group_openid = getattr(message, "group_openid", None)
    api = getattr(message, "_api", None) or client_api
    author = getattr(message, "author", None)
    user_openid = getattr(author, "user_openid", None) or getattr(message, "user_openid", None)
    guild_id = getattr(message, "guild_id", None)
    msg_id = getattr(message, "id", None)
    markdown_payload = {"content": markdown_content} if markdown_content else None

    if markdown_payload and api is not None:
        try:
            if user_openid and hasattr(api, "post_c2c_message"):
                await _maybe_await(
                    api.post_c2c_message(
                        openid=user_openid,
                        msg_type=2,
                        msg_id=msg_id,
                        markdown=markdown_payload,
                    )
                )
                return
            if guild_id and hasattr(api, "post_dms"):
                await _maybe_await(api.post_dms(guild_id=guild_id, msg_id=msg_id, markdown=markdown_payload))
                return
            if group_openid and hasattr(api, "post_group_message"):
                await _maybe_await(
                    api.post_group_message(
                        group_openid=group_openid,
                        msg_type=2,
                        msg_id=msg_id,
                        markdown=markdown_payload,
                    )
                )
                return
        except Exception as e:
            _record_reply_error(e)
            logger.warning("QQ markdown reply failed; falling back to text: %s", e)

    if user_openid and api is not None and hasattr(api, "post_c2c_message"):
        await _maybe_await(
            api.post_c2c_message(
                openid=user_openid,
                msg_type=0,
                msg_id=msg_id,
                content=content,
            )
        )
        return

    if guild_id and api is not None and hasattr(api, "post_dms"):
        await _maybe_await(api.post_dms(guild_id=guild_id, content=content, msg_id=msg_id))
        return

    if group_openid and api is not None and hasattr(api, "post_group_message"):
        await _maybe_await(
            api.post_group_message(
                group_openid=group_openid,
                msg_type=0,
                msg_id=msg_id,
                content=content,
            )
        )
        return

    reply = getattr(message, "reply", None)
    if callable(reply):
        await _maybe_await(reply(content=content))
        return

    raise RuntimeError("QQ message object does not support replying")


class LolStatsQQBotClient(_BotBase):
    def __init__(
        self,
        *args: Any,
        flask_app: Any,
        config: QQBotConfig,
        llm_runner: Callable[..., dict[str, Any]] = run_llm_chat_turns,
        http_get_factory: Callable[[Any], Callable[[str], tuple[int, str]]] = flask_test_client_getter,
        **kwargs: Any,
    ) -> None:
        if botpy is not None:
            try:
                super().__init__(*args, **kwargs)
            except TypeError:
                if args or kwargs:
                    raise
        elif args or kwargs:
            raise RuntimeError("缺少依赖 qq-botpy，无法创建真实 QQ Bot 客户端")
        self._flask_app = flask_app
        self._config = config
        self._llm_runner = llm_runner
        self._http_get_factory = http_get_factory
        self._contexts: dict[str, list[dict[str, str]]] = {}
        self._context_updated_at: dict[str, str] = {}
        self._context_lock = threading.RLock()
        self._semaphore = asyncio.Semaphore(config.max_concurrent_requests)

    async def on_ready(self) -> None:
        robot_name = getattr(getattr(self, "robot", None), "name", "")
        logger.info("QQ Bot ready: %s", robot_name or "(unknown)")

    async def on_group_at_message_create(self, message: Any) -> None:
        await self.handle_group_at_message(message)

    async def on_c2c_message_create(self, message: Any) -> None:
        await self.handle_private_message(message)

    async def on_direct_message_create(self, message: Any) -> None:
        await self.handle_private_message(message)

    async def handle_private_message(self, message: Any) -> None:
        _record_event("private")
        robot = getattr(self, "_robot_for_tests", None) or getattr(self, "robot", None)
        if _is_self_message(message, robot):
            return

        user_key = _message_user_key(message)
        if not is_user_allowed(user_key, self._config.user_allowlist):
            logger.info("QQ Bot ignored message from non-allowlisted user: %s", user_key)
            return

        question = clean_private_text(getattr(message, "content", ""))
        if not question:
            return

        async with self._semaphore:
            loop = asyncio.get_running_loop()
            answer = await loop.run_in_executor(None, self._run_llm_sync, f"private:{user_key}", question)

        try:
            qq_markdown = markdown_to_qq_markdown(answer)
            for chunk in split_reply_text(qq_markdown, max_chars=self._config.reply_max_chars, max_chunks=2):
                await send_qq_reply(
                    message,
                    markdown_to_qq_text(chunk),
                    client_api=getattr(self, "api", None),
                    markdown_content=chunk,
                )
        except Exception as e:
            _record_reply_error(e)
            logger.warning("QQ Bot private reply failed: %s", e)

    async def handle_group_at_message(self, message: Any) -> None:
        _record_event("group")
        robot = getattr(self, "_robot_for_tests", None) or getattr(self, "robot", None)
        if _is_self_message(message, robot):
            return

        group_key = _message_group_key(message)
        if not is_group_allowed(group_key, self._config.group_allowlist):
            logger.info("QQ Bot ignored message from non-allowlisted group: %s", group_key)
            return

        question = clean_group_at_text(
            getattr(message, "content", ""),
            robot_name=getattr(robot, "name", None),
            robot_id=getattr(robot, "id", None),
        )
        if not question:
            return

        async with self._semaphore:
            loop = asyncio.get_running_loop()
            answer = await loop.run_in_executor(None, self._run_llm_sync, f"group:{group_key}", question)

        try:
            qq_markdown = markdown_to_qq_markdown(answer)
            for chunk in split_reply_text(qq_markdown, max_chars=self._config.reply_max_chars, max_chunks=2):
                await send_qq_reply(
                    message,
                    markdown_to_qq_text(chunk),
                    client_api=getattr(self, "api", None),
                    markdown_content=chunk,
                )
        except Exception as e:
            _record_reply_error(e)
            logger.warning("QQ Bot group reply failed: %s", e)

    def _run_llm_sync(self, group_key: str, question: str) -> str:
        with self._context_lock:
            history = trim_context_messages(list(self._contexts.get(group_key, [])), self._config.context_turns)
        messages = [*history, {"role": "user", "content": question}]

        try:
            out = self._llm_runner(messages, http_get=self._http_get_factory(self._flask_app))
        except requests.HTTPError as e:
            logger.warning("QQ Bot LLM HTTPError: %s", e)
            answer = f"查询失败：上游 LLM 请求失败。{str(e)[:120]}"
            self._save_context_turn(group_key, question, answer)
            return answer
        except LlmUpstreamError as e:
            logger.warning("QQ Bot LLM upstream error: %s", e)
            answer = f"查询失败：{str(e)[:180]}"
            self._save_context_turn(group_key, question, answer)
            return answer
        except Exception as e:
            logger.warning("QQ Bot query failed: %s", e)
            answer = f"查询失败：{str(e)[:180]}"
            self._save_context_turn(group_key, question, answer)
            return answer

        if not out.get("ok"):
            error = str(out.get("error") or "").strip() or "LLM 未配置或返回失败"
            answer = f"查询失败：{error[:180]}"
            self._save_context_turn(group_key, question, answer)
            return answer

        answer = str(out.get("answer") or "").strip() or "查到了，但模型没有生成文字回复。"
        self._save_context_turn(group_key, question, answer)
        return answer

    def _save_context_turn(self, group_key: str, question: str, answer: str) -> None:
        with self._context_lock:
            current = self._contexts.get(group_key, [])
            current = trim_context_messages(
                [*current, {"role": "user", "content": question}, {"role": "assistant", "content": answer}],
                self._config.context_turns,
            )
            self._contexts[group_key] = current
            self._context_updated_at[group_key] = _now_iso()

    def conversation_snapshots(self, *, max_conversations: int = 50, max_messages: int = 40) -> list[dict[str, Any]]:
        with self._context_lock:
            items: list[dict[str, Any]] = []
            for conv_id, messages in self._contexts.items():
                kind, _, peer = conv_id.partition(":")
                kind = kind or "unknown"
                peer = peer or conv_id
                label_kind = "私聊" if kind == "private" else "群聊" if kind == "group" else "会话"
                peer_tail = peer[-8:] if len(peer) > 8 else peer
                items.append(
                    {
                        "id": conv_id,
                        "kind": kind,
                        "peer": peer,
                        "label": f"{label_kind} · ...{peer_tail}" if peer_tail else label_kind,
                        "updated_at": self._context_updated_at.get(conv_id),
                        "message_count": len(messages),
                        "messages": [dict(m) for m in messages[-max_messages:]],
                    }
                )
            items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
            return items[:max(1, int(max_conversations))]


def _create_bot_client(flask_app: Any, config: QQBotConfig) -> LolStatsQQBotClient:
    if botpy is None:
        raise RuntimeError("缺少依赖 qq-botpy，请先执行 python -m pip install -r requirements.txt")

    # Official qq-botpy C2C examples subscribe C2C with public_messages=True.
    intents = botpy.Intents(public_messages=True)
    if hasattr(intents, "direct_message"):
        try:
            intents.direct_message = True
        except Exception:
            logger.info("当前 qq-botpy Intents 不支持 direct_message 赋值，已仅订阅 public_messages")
    try:
        return LolStatsQQBotClient(intents=intents, is_sandbox=config.sandbox, flask_app=flask_app, config=config)
    except TypeError:
        logger.info("当前 qq-botpy Client 不支持 is_sandbox 参数，已按普通模式启动")
        return LolStatsQQBotClient(intents=intents, flask_app=flask_app, config=config)


def start_qq_bot_background(flask_app: Any, settings: dict[str, Any] | None) -> dict[str, Any]:
    config = load_qq_bot_config(settings)
    with _runtime_lock:
        thread = _runtime.get("thread")
        if thread is not None and thread.is_alive():
            return qq_bot_status(settings)

        _runtime["last_error"] = ""
        _runtime["stopped_at"] = None

        if not config.enabled:
            return qq_bot_status(settings)
        if not config.configured:
            _runtime["last_error"] = "QQ Bot 已启用，但缺少 app_id 或 app_secret"
            logger.warning(_runtime["last_error"])
            return qq_bot_status(settings)
        if botpy is None:
            _runtime["last_error"] = "缺少依赖 qq-botpy，请先执行 python -m pip install -r requirements.txt"
            logger.warning(_runtime["last_error"])
            return qq_bot_status(settings)

        thread = threading.Thread(
            target=_run_qq_bot_thread,
            args=(flask_app, config),
            name="lol-stats-qq-bot",
            daemon=True,
        )
        _runtime["thread"] = thread
        _runtime["started_at"] = _now_iso()
        thread.start()
        return qq_bot_status(settings)


def _run_qq_bot_thread(flask_app: Any, config: QQBotConfig) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        client = _create_bot_client(flask_app, config)
        with _runtime_lock:
            _runtime["client"] = client
            _runtime["last_error"] = ""
        logger.info("QQ Bot starting in background thread")
        client.run(appid=config.app_id, secret=config.app_secret)
    except Exception as e:
        logger.exception("QQ Bot stopped with error: %s", e)
        with _runtime_lock:
            _runtime["last_error"] = str(e)
    finally:
        with _runtime_lock:
            _runtime["stopped_at"] = _now_iso()
        try:
            loop.close()
        except Exception:
            logger.debug("QQ Bot event loop close failed", exc_info=True)


def qq_bot_status(settings: dict[str, Any] | None) -> dict[str, Any]:
    config = load_qq_bot_config(settings)
    with _runtime_lock:
        thread = _runtime.get("thread")
        running = bool(thread is not None and thread.is_alive())
        return {
            "enabled": config.enabled,
            "configured": config.configured,
            "running": running,
            "sandbox": config.sandbox,
            "user_allowlist_count": len(config.user_allowlist),
            "group_allowlist_count": len(config.group_allowlist),
            "context_turns": config.context_turns,
            "reply_max_chars": config.reply_max_chars,
            "max_concurrent_requests": config.max_concurrent_requests,
            "botpy_installed": botpy is not None,
            "started_at": _runtime.get("started_at"),
            "stopped_at": _runtime.get("stopped_at"),
            "last_event_at": _runtime.get("last_event_at"),
            "last_event_type": _runtime.get("last_event_type") or "",
            "private_message_count": _runtime.get("private_message_count") or 0,
            "group_message_count": _runtime.get("group_message_count") or 0,
            "last_reply_error": _redact_sensitive_text(_runtime.get("last_reply_error") or "", config),
            "last_error": _redact_sensitive_text(_runtime.get("last_error") or "", config),
        }


def qq_bot_conversations(settings: dict[str, Any] | None) -> dict[str, Any]:
    status = qq_bot_status(settings)
    with _runtime_lock:
        client = _runtime.get("client")
    conversations: list[dict[str, Any]] = []
    if client is not None and hasattr(client, "conversation_snapshots"):
        conversations = client.conversation_snapshots()
    return {**status, "conversations": conversations}
