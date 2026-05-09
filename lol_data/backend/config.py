# -*- coding: utf-8 -*-
"""加载 lol_data/config/settings.json（可复制 settings.example.json）。"""

from __future__ import annotations

import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIG = _ROOT / "config" / "settings.json"
_EXAMPLE = _ROOT / "config" / "settings.example.json"


def load_settings(path: str | None = None) -> dict:
    """读取 JSON 配置；若不存在则从 example 读取默认结构。"""
    p = Path(path) if path else _DEFAULT_CONFIG
    if not p.is_file():
        if _EXAMPLE.is_file():
            with open(_EXAMPLE, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def database_abs_path(settings: dict) -> Path:
    """解析 SQLite 文件绝对路径。"""
    rel = settings.get("database_path") or "database/lol_stats.db"
    raw = Path(rel)
    if raw.is_absolute():
        return raw
    return (_ROOT / raw).resolve()


def ensure_config_file() -> None:
    """若尚无 settings.json，则从 example 复制一份（便于首次运行）。"""
    if _DEFAULT_CONFIG.is_file():
        return
    if _EXAMPLE.is_file():
        _DEFAULT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        import shutil

        shutil.copy(_EXAMPLE, _DEFAULT_CONFIG)
