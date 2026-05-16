# -*- coding: utf-8 -*-
"""
LLM 编排：调用 OpenAI-compatible Chat Completions，并在服务端循环执行 tools（HTTP 转发到本机 REST）。

配置优先级：环境变量 > config/settings.json 的 llm 段。
  OPENAI_API_KEY / LLM_API_KEY — Bearer Token
  LLM_API_BASE / settings.llm.api_base — 默认 https://api.openai.com/v1（勿尾缀 /chat/completions）
  LLM_MODEL / settings.llm.model — 默认 gpt-4o-mini
  LLM_HTTPS_PROXY / HTTPS_PROXY / settings.llm.proxy — 访问 API 的 HTTP(S) 代理（可选）
  LLM_MAX_RETRIES / settings.llm.max_retries — 网络/SSL 失败重试次数，默认 4
  LLM_TIMEOUT / settings.llm.timeout_seconds — 单次请求超时秒数，默认 180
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
import time
from typing import Any, Callable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import load_settings
from llm_tools import TOOL_DEFINITIONS, execute_tool_http

logger = logging.getLogger(__name__)

_SESSION: requests.Session | None = None


class LlmUpstreamError(RuntimeError):
    """上游 LLM HTTP/网络错误（已转为用户可读说明）。"""


def _llm_cfg() -> dict[str, Any]:
    raw = load_settings().get("llm")
    return raw if isinstance(raw, dict) else {}

DEFAULT_SYSTEM_PROMPT = (
    "你是「LOL 战绩统计」助手的问答接口。用户会问中文问题（例如谁玩得坑、谁某英雄最强、双排胜率等）。"
    "你必须先调用提供的工具从本地数据库拉取数据，再基于工具返回作答；不要编造战绩。"
    "【玩法 mode】每次调用带 mode 的统计工具时，必须根据用户问题显式传入："
    "大乱斗/嚎哭深渊/ARAM → aram_like；召唤师峡谷/峡谷/排位/匹配 → sr_like；"
    "斗魂竞技场 → arena_like；明确要全部玩法 → all；未指明且与峡谷开黑无关时可 all。"
    "问大乱斗时不要使用 stats_lane_performance（该工具仅召唤师峡谷分路）。"
    "若问题涉及「坑」「战犯」「送」，优先 stats_fun_war_criminal 或 stats_fun_feed_index；"
    "分路强弱（仅峡谷）用 stats_lane_performance；队内指标分布用 stats_rankings_metric_boxplots；"
    "名场面/多杀用 stats_fun_highlights；玄学签用 stats_fun_daily_omen。"
    "若涉及特定英雄，可先 stats_champions_played 查 champion_id，再 stats_heroes_by_champion。"
    "两人同队且其中一人玩某英雄用 stats_duo_same_team 的 champion_id；仅 A 或仅 B 玩用 champion_id_a / champion_id_b。"
    "已知数字 user_id 时可用 stats_user_stats_by_id / stats_user_trends_by_id / stats_user_heroes_by_id。"
    "若缺少 user_id，可先 stats_list_users 或 stats_user_lookup。"
    "说明口径：多数趣味指标基于开黑/绑定玩家数据集，详见返回 JSON 中的说明字段。"
    "追问时可结合对话里已有的 tool 返回数据，不必重复调用相同工具，除非用户改了时间范围或玩法。"
)


def _api_key() -> str | None:
    env = (os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY") or "").strip()
    if env:
        return env
    return (_llm_cfg().get("api_key") or "").strip() or None


def _internal_base_url() -> str:
    raw = (os.environ.get("STATS_API_INTERNAL_BASE") or "").strip()
    if raw:
        return raw.rstrip("/")
    port = int(os.environ.get("FLASK_PORT") or "5050")
    return f"http://127.0.0.1:{port}"


def _chat_completions_url() -> str:
    base = (
        os.environ.get("LLM_API_BASE")
        or _llm_cfg().get("api_base")
        or "https://api.openai.com/v1"
    )
    return f"{str(base).rstrip('/')}/chat/completions"


def _model_name() -> str:
    return (
        os.environ.get("LLM_MODEL") or _llm_cfg().get("model") or "gpt-4o-mini"
    ).strip()


def _api_base_display() -> str:
    raw = os.environ.get("LLM_API_BASE") or _llm_cfg().get("api_base") or "https://api.openai.com/v1"
    return str(raw).rstrip("/")


def _timeout_sec() -> float:
    raw = os.environ.get("LLM_TIMEOUT") or _llm_cfg().get("timeout_seconds") or 180
    return max(30.0, float(raw))


def _max_retries() -> int:
    raw = os.environ.get("LLM_MAX_RETRIES") or _llm_cfg().get("max_retries") or 4
    return max(1, min(int(raw), 8))


def _proxy_url() -> str | None:
    for key in ("LLM_HTTPS_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        v = (os.environ.get(key) or "").strip()
        if v:
            return v
    v = (_llm_cfg().get("proxy") or "").strip()
    return v or None


def _http_session() -> requests.Session:
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    s = requests.Session()
    retry = Retry(
        total=2,
        connect=2,
        read=2,
        status=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["POST"]),
        backoff_factor=1.0,
        raise_on_status=False,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    proxy = _proxy_url()
    if proxy:
        s.proxies.update({"http": proxy, "https": proxy})
        logger.info("LLM HTTP 代理已启用: %s", proxy)
    _SESSION = s
    return s


def _is_retriable_request_error(exc: BaseException) -> bool:
    if isinstance(exc, requests.exceptions.Timeout):
        return True
    if isinstance(exc, requests.exceptions.ConnectionError):
        return True
    if isinstance(exc, requests.exceptions.SSLError):
        return True
    if isinstance(exc, requests.exceptions.ChunkedEncodingError):
        return True
    return False


def _friendly_upstream_error(exc: BaseException) -> str:
    msg = str(exc).strip()
    low = msg.lower()
    if isinstance(exc, requests.exceptions.SSLError) or "ssl" in low or "unexpected_eof" in low or "eof occurred" in low:
        proxy_hint = ""
        if not _proxy_url():
            proxy_hint = "；若使用 Clash 等，可在 config/settings.json 的 llm.proxy 填 http://127.0.0.1:7890 后重启后端"
        return (
            "连接 DeepSeek API 时 SSL/网络中断（多为网络不稳、防火墙或需代理）。"
            f"请稍后重试{proxy_hint}。详情: {msg[:240]}"
        )
    if "timed out" in low or "timeout" in low:
        return f"连接 DeepSeek API 超时（可增大 settings.json 的 llm.timeout_seconds）。详情: {msg[:240]}"
    if "connection" in low or "resolve" in low:
        return f"无法连接 DeepSeek API，请检查网络与 api_base。详情: {msg[:240]}"
    return f"上游 LLM 请求失败: {msg[:400]}"


def llm_status_dict() -> dict[str, Any]:
    """供 /api/llm/status，不含密钥。"""
    return {
        "configured": _api_key() is not None,
        "model": _model_name(),
        "api_base": _api_base_display(),
        "proxy_configured": _proxy_url() is not None,
        "max_retries": _max_retries(),
        "timeout_seconds": _timeout_sec(),
    }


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
            if role == "assistant":
                if m.get("tool_calls") is not None:
                    item["tool_calls"] = m.get("tool_calls")
                # DeepSeek 思考/推理模型在后续轮次必须原样回传
                if m.get("reasoning_content") is not None:
                    item["reasoning_content"] = m.get("reasoning_content")
        out.append(item)
    return out


def _assistant_record_from_api(msg: dict[str, Any]) -> dict[str, Any]:
    """从 Chat Completions 的 message 构造可回传的 assistant 记录（含 DeepSeek reasoning_content）。"""
    record: dict[str, Any] = {"role": "assistant"}
    if msg.get("reasoning_content") is not None:
        record["reasoning_content"] = msg.get("reasoning_content")
    if "content" in msg:
        record["content"] = msg.get("content")
    elif msg.get("tool_calls"):
        record["content"] = None
    if msg.get("tool_calls"):
        record["tool_calls"] = msg.get("tool_calls")
    return record


def _ensure_system(messages: list[dict[str, Any]], system_prompt: str | None) -> list[dict[str, Any]]:
    msgs = _normalize_messages(messages)
    prompt = (system_prompt or DEFAULT_SYSTEM_PROMPT).strip()
    if not msgs or msgs[0].get("role") != "system":
        return [{"role": "system", "content": prompt}, *msgs]
    return msgs


def context_messages_for_client(messages_final: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    供前端下一轮原样回传：含 user / assistant（含 tool_calls、reasoning_content）/ tool，不含 system。
    """
    out: list[dict[str, Any]] = []
    for m in messages_final:
        if not isinstance(m, dict) or m.get("role") == "system":
            continue
        out.append(dict(m))
    return out


def _success_chat_result(
    msgs: list[dict[str, Any]],
    answer: str,
    *,
    finish_reason: str = "",
    debug_rounds: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": True,
        "answer": answer,
        "messages_final": msgs,
        "context_messages": context_messages_for_client(msgs),
        "finish_reason": finish_reason,
    }
    if debug_rounds is not None:
        out["debug_rounds"] = debug_rounds
    return out


def _post_chat(
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] = "auto",
) -> dict[str, Any]:
    key = _api_key()
    if not key:
        raise RuntimeError("缺少 LLM 密钥（环境变量或 settings.json llm.api_key）")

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
    session = _http_session()
    timeout = _timeout_sec()
    attempts = _max_retries()
    last_exc: BaseException | None = None

    for attempt in range(attempts):
        try:
            r = session.post(url, headers=headers, json=body, timeout=timeout)
            if not r.ok:
                logger.warning("LLM HTTP %s: %s", r.status_code, r.text[:2000])
                r.raise_for_status()
            return r.json()
        except requests.HTTPError:
            raise
        except requests.RequestException as e:
            last_exc = e
            if attempt + 1 < attempts and _is_retriable_request_error(e):
                wait = 1.5 * (attempt + 1)
                logger.warning(
                    "LLM 请求失败，%ss 后重试 (%s/%s): %s",
                    wait,
                    attempt + 2,
                    attempts,
                    e,
                )
                time.sleep(wait)
                continue
            raise LlmUpstreamError(_friendly_upstream_error(e)) from e

    raise LlmUpstreamError(_friendly_upstream_error(last_exc or RuntimeError("未知网络错误")))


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
      ok, answer, messages_final, context_messages（下一轮回传，含历史 tool 结果）, debug_rounds（可选）
    """
    scope = time_range_override if isinstance(time_range_override, dict) else None
    internal_base = _internal_base_url()

    msgs = _ensure_system(messages, system_prompt)
    debug_rounds: list[dict[str, Any]] = []

    if _api_key() is None:
        return {
            "ok": False,
            "error": "未配置 LLM 密钥（环境变量 OPENAI_API_KEY / LLM_API_KEY，或 config/settings.json 的 llm.api_key）",
            "answer": "",
            "messages_final": msgs,
            "context_messages": context_messages_for_client(msgs),
            "debug_rounds": debug_rounds if debug else None,
        }

    tools = TOOL_DEFINITIONS

    for round_i in range(max_tool_rounds):
        data = _post_chat(msgs, tools=tools, tool_choice="auto")
        choice0 = (data.get("choices") or [{}])[0]
        msg = choice0.get("message") or {}
        finish = (choice0.get("finish_reason") or "").strip()

        msgs.append(_assistant_record_from_api(msg))

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            text = (msg.get("content") or "").strip()
            return _success_chat_result(
                msgs,
                text,
                finish_reason=finish,
                debug_rounds=debug_rounds if debug else None,
            )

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
        "context_messages": context_messages_for_client(msgs),
        "debug_rounds": debug_rounds if debug else None,
    }
