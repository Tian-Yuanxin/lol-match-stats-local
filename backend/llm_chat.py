# -*- coding: utf-8 -*-
"""
LLM 编排：调用 OpenAI-compatible Chat Completions，并在服务端循环执行 tools（HTTP 转发到本机 REST）。

环境变量（任选其一密钥）：
  OPENAI_API_KEY 或 LLM_API_KEY — LLM Bearer Token
  LLM_API_BASE — 默认 https://api.openai.com/v1（兼容多数代理；勿尾缀 /chat/completions）
  LLM_MODEL — 默认 gpt-4o-mini
  STATS_API_INTERNAL_BASE — 工具 HTTP 目标根，默认 http://127.0.0.1:5050（须与本进程监听一致）

本仓库 HTTP：
  GET /api/llm/tools — 返回 data.tools（OpenAI `tools` 数组）
  GET /api/llm/chat/spec — 请求/响应字段说明
  POST /api/llm/chat — 见下方 curl

示例 curl（PowerShell 注意引号转义）：
  curl -s http://127.0.0.1:5050/api/llm/chat ^
    -H "Content-Type: application/json" ^
    -d "{\\"messages\\":[{\\"role\\":\\"user\\",\\"content\\":\\"今晚谁最坑？\\"}],\\"time_range_override\\":{\\"mode\\":\\"sr_like\\"}}"
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable

import requests

from llm_tools import TOOL_DEFINITIONS, execute_tool_http

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = (
    "你是「LOL 战绩统计」助手的问答接口。用户会问中文问题（例如谁玩得坑、谁某英雄最强、双排胜率等）。"
    "你必须先调用提供的工具从本地数据库拉取数据，再基于工具返回作答；不要编造战绩。"
    "若问题涉及「坑」「战犯」「送」，优先使用 stats_fun_war_criminal 或 stats_fun_feed_index；"
    "若涉及特定英雄，可先 stats_champions_played 查 champion_id，再 stats_heroes_by_champion。"
    "若缺少 riot_id 或 user_id，可先 stats_list_users。"
    "说明口径：多数趣味指标基于开黑/绑定玩家数据集，详见返回 JSON 中的说明字段。"
)


def _api_key() -> str | None:
    return (os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY") or "").strip() or None


def _internal_base_url() -> str:
    raw = (os.environ.get("STATS_API_INTERNAL_BASE") or "").strip()
    if raw:
        return raw.rstrip("/")
    port = int(os.environ.get("FLASK_PORT") or "5050")
    return f"http://127.0.0.1:{port}"


def _chat_completions_url() -> str:
    base = (os.environ.get("LLM_API_BASE") or "https://api.openai.com/v1").rstrip("/")
    return f"{base}/chat/completions"


def _model_name() -> str:
    return (os.environ.get("LLM_MODEL") or "gpt-4o-mini").strip()


def _normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role not in ("system", "user", "assistant", "tool"):
            continue
        item: dict[str, Any] = {"role": role}
        if role == "tool":
            tcid = m.get("tool_call_id")
            if not tcid:
                continue
            item["tool_call_id"] = str(tcid)
            item["content"] = m.get("content") if m.get("content") is not None else ""
        else:
            if m.get("content") is not None:
                item["content"] = m.get("content")
            if role == "assistant" and m.get("tool_calls") is not None:
                item["tool_calls"] = m.get("tool_calls")
        out.append(item)
    return out


def _ensure_system(messages: list[dict[str, Any]], system_prompt: str | None) -> list[dict[str, Any]]:
    msgs = _normalize_messages(messages)
    prompt = (system_prompt or DEFAULT_SYSTEM_PROMPT).strip()
    if not msgs or msgs[0].get("role") != "system":
        return [{"role": "system", "content": prompt}, *msgs]
    return msgs


def _post_chat(
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] = "auto",
) -> dict[str, Any]:
    key = _api_key()
    if not key:
        raise RuntimeError("缺少 OPENAI_API_KEY 或 LLM_API_KEY")

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "model": _model_name(),
        "messages": messages,
        "temperature": 0.2,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = tool_choice

    url = _chat_completions_url()
    r = requests.post(url, headers=headers, json=body, timeout=180)
    if not r.ok:
        logger.warning("LLM HTTP %s: %s", r.status_code, r.text[:2000])
        r.raise_for_status()
    return r.json()


def run_llm_chat_turns(
    messages: list[dict[str, Any]],
    *,
    time_range_override: dict[str, Any] | None = None,
    system_prompt: str | None = None,
    max_tool_rounds: int = 12,
    debug: bool = False,
    http_get: Callable[[str], tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """
    返回:
      ok, answer (最终 assistant 文本), messages_final, debug_rounds (可选)
    """
    scope = time_range_override if isinstance(time_range_override, dict) else None
    internal_base = _internal_base_url()

    msgs = _ensure_system(messages, system_prompt)
    debug_rounds: list[dict[str, Any]] = []

    if _api_key() is None:
        return {
            "ok": False,
            "error": "未配置 OPENAI_API_KEY / LLM_API_KEY",
            "answer": "",
            "messages_final": msgs,
            "debug_rounds": debug_rounds if debug else None,
        }

    tools = TOOL_DEFINITIONS

    for round_i in range(max_tool_rounds):
        data = _post_chat(msgs, tools=tools, tool_choice="auto")
        choice0 = (data.get("choices") or [{}])[0]
        msg = choice0.get("message") or {}
        finish = (choice0.get("finish_reason") or "").strip()

        assistant_record: dict[str, Any] = {"role": "assistant"}
        if msg.get("content"):
            assistant_record["content"] = msg.get("content")
        if msg.get("tool_calls"):
            assistant_record["tool_calls"] = msg.get("tool_calls")
        msgs.append(assistant_record)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            text = (msg.get("content") or "").strip()
            out = {"ok": True, "answer": text, "messages_final": msgs, "finish_reason": finish}
            if debug:
                out["debug_rounds"] = debug_rounds
            return out

        round_debug: dict[str, Any] = {"round": round_i, "tool_calls": [], "internal_base": internal_base}
        for tc in tool_calls:
            tc_id = tc.get("id") or ""
            fn = (tc.get("function") or {})
            name = fn.get("name") or ""
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
            except json.JSONDecodeError:
                args = {}

            payload_text = execute_tool_http(
                name,
                args,
                internal_base=internal_base,
                scope=scope,
                http_get=http_get,
            )
            round_debug["tool_calls"].append({"name": name, "args": args, "chars": len(payload_text)})
            msgs.append({"role": "tool", "tool_call_id": str(tc_id), "content": payload_text})

        if debug:
            debug_rounds.append(round_debug)

    return {
        "ok": False,
        "error": f"超过最大工具轮次 {max_tool_rounds}",
        "answer": "",
        "messages_final": msgs,
        "debug_rounds": debug_rounds if debug else None,
    }
