# -*- coding: utf-8 -*-
"""加载 LeagueAkari 同源的 league-servers.json，解析 matchHistory 根 URL。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent


def league_servers_json_path(settings: dict) -> Path:
    sgp = settings.get("sgp") or {}
    raw = (sgp.get("league_servers_json_path") or "").strip()
    if raw:
        p = Path(raw)
        return p.resolve() if p.is_absolute() else (_ROOT / p).resolve()
    return (_ROOT / "config" / "league-servers.json").resolve()


def load_league_servers_table(settings: dict) -> dict[str, dict[str, Any]]:
    """合并内置 JSON 与 settings.sgp.servers（后者覆盖同 ID 字段）。"""
    path = league_servers_json_path(settings)
    builtin: dict[str, dict[str, Any]] = {}
    if path.is_file():
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            servers = data.get("servers") or {}
            builtin = {str(k).upper(): v for k, v in servers.items() if isinstance(v, dict)}
        except (OSError, json.JSONDecodeError):
            pass
    overrides = (settings.get("sgp") or {}).get("servers") or {}
    merged = dict(builtin)
    for k, v in overrides.items():
        if not isinstance(v, dict):
            continue
        key = str(k).upper()
        cur = dict(merged.get(key) or {})
        cur.update(v)
        merged[key] = cur
    return merged


def match_history_base_from_table(table: dict[str, dict[str, Any]], server_id: str) -> str:
    sid = server_id.strip().upper()
    entry = table.get(sid) or {}
    return (
        (entry.get("matchHistory") or entry.get("match_history_base") or "").strip().rstrip("/")
    )


def common_base_from_table(table: dict[str, dict[str, Any]], server_id: str) -> str:
    """SGP summoner-ledge / 通用接口根 URL（league-servers.json 的 common）。"""
    sid = server_id.strip().upper()
    entry = table.get(sid) or {}
    return (entry.get("common") or "").strip().rstrip("/")


def _zh_server_labels(settings: dict) -> dict[str, str]:
    """server_id -> zh-CN 展示名。"""
    path = league_servers_json_path(settings)
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        raw = (data.get("serverNames") or {}).get("zh-CN") or {}
        return {str(k).upper(): str(v) for k, v in raw.items() if isinstance(v, str)}
    except (OSError, json.JSONDecodeError):
        return {}


def resolve_sgp_server_input(settings: dict, raw: str, *, lang: str = "zh-CN") -> tuple[str | None, str | None]:
    """
    将用户输入解析为 SGP 区服 ID。
    支持：TENCENT_XXX、以及 league-servers.json 里该区服的本地化名称（默认 zh-CN 精确/唯一前缀/唯一子串匹配）。
    返回 (server_id, error_message)；成功时 error 为 None。
    """
    q = (raw or "").strip()
    if not q:
        return None, None
    table = load_league_servers_table(settings)
    qu = q.upper()
    if qu in table and match_history_base_from_table(table, qu):
        return qu, None

    zh = _zh_server_labels(settings) if lang == "zh-CN" else {}
    candidates: list[tuple[str, str]] = []
    for sid in table:
        sid_u = str(sid).upper()
        if not match_history_base_from_table(table, sid_u):
            continue
        label = (zh.get(sid_u) or sid_u).strip()
        candidates.append((sid_u, label))

    q_compact = q.replace(" ", "")
    for sid_u, label in candidates:
        if q == label or q_compact == label.replace(" ", ""):
            return sid_u, None

    subs = [(s, l) for s, l in candidates if q in l]
    if len(subs) == 1:
        return subs[0][0], None
    prefs = [(s, l) for s, l in candidates if l.startswith(q)]
    if len(prefs) == 1:
        return prefs[0][0], None
    rev = [(s, l) for s, l in candidates if l and l in q]
    if len(rev) == 1:
        return rev[0][0], None

    if len(subs) > 1:
        names = "、".join(l for _, l in subs[:12])
        return None, f"「{q}」匹配到多个区服：{names}，请写全称（如 联盟五区）"
    if len(prefs) > 1:
        names = "、".join(l for _, l in prefs[:12])
        return None, f"「{q}」前缀匹配到多个区服：{names}，请写更完整的名称"
    return None, (
        f"无法识别区服「{q}」。可填写腾讯大区中文名（如 联盟五区、艾欧尼亚）或 ID（如 TENCENT_TJ101）。"
    )


def server_display_name(settings: dict, server_id: str, lang: str = "zh-CN") -> str | None:
    """可选：用于日志或 API 展示。"""
    path = league_servers_json_path(settings)
    if not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        names = (data.get("serverNames") or {}).get(lang) or {}
        return names.get(server_id.strip().upper())
    except (OSError, json.JSONDecodeError):
        return None
