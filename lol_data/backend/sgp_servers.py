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
