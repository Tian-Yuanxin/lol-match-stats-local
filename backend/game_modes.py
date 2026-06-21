# -*- coding: utf-8 -*-
"""玩法大类：召唤师峡谷 / 大乱斗 / 斗魂等（queue_id 优先，其次 map_id、game_mode）。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _ROOT / "config" / "game_mode_buckets.json"

MODE_BUCKETS = frozenset({"sr_like", "aram_like", "arena_like", "other"})
MODE_BUCKET_LABELS = {
    "all": "全部玩法",
    "sr_like": "召唤师峡谷",
    "aram_like": "极地大乱斗·嚎哭深渊系",
    "arena_like": "斗魂竞技场",
    "other": "其它",
}

_cfg_cache: dict[str, Any] | None = None


def load_game_mode_config() -> dict[str, Any]:
    global _cfg_cache
    if _cfg_cache is not None:
        return _cfg_cache
    if not _CONFIG_PATH.is_file():
        _cfg_cache = {
            "default_bucket": "other",
            "map_id_to_bucket": {"11": "sr_like", "12": "aram_like", "30": "arena_like"},
            "queue_id_to_bucket": {},
            "game_mode_to_bucket": {},
            "queue_display_names": {},
        }
        return _cfg_cache
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        _cfg_cache = json.load(f)
    return _cfg_cache


def normalize_mode_arg(mode: str | None) -> str:
    """Query 参数 mode：all | sr_like | aram_like | arena_like | other"""
    m = (mode or "all").strip().lower()
    if m in ("", "all", "any"):
        return "all"
    if m in MODE_BUCKETS:
        return m
    return "all"


def _to_int_or_none(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def resolve_mode_bucket(
    map_id: Any,
    queue_id: Any,
    game_mode: Any,
) -> str:
    cfg = load_game_mode_config()
    default_b = str(cfg.get("default_bucket") or "other")
    if default_b not in MODE_BUCKETS:
        default_b = "other"

    qid = _to_int_or_none(queue_id)
    if qid is not None:
        key = str(qid)
        hit = (cfg.get("queue_id_to_bucket") or {}).get(key)
        if hit in MODE_BUCKETS:
            return str(hit)

    mid = _to_int_or_none(map_id)
    if mid is not None:
        key = str(mid)
        hit = (cfg.get("map_id_to_bucket") or {}).get(key)
        if hit in MODE_BUCKETS:
            return str(hit)

    gm = str(game_mode or "").strip().upper()
    if gm:
        hit = (cfg.get("game_mode_to_bucket") or {}).get(gm)
        if hit in MODE_BUCKETS:
            return str(hit)

    return default_b


def queue_display_name(queue_id: Any) -> str:
    try:
        qid = _to_int_or_none(queue_id)
        key = str(qid) if qid is not None else ""
    except Exception:
        key = ""
    names = load_game_mode_config().get("queue_display_names") or {}
    return str(names.get(key) or (f"队列 {key}" if key else "未知队列"))


def _sql_col(alias: str, col: str) -> str:
    return f"{alias}.{col}" if alias else col


def mode_bucket_sql_expr(alias: str = "") -> str:
    """
    与 resolve_mode_bucket 一致：queue_id → map_id → game_mode → default_bucket。
    用于 battle 表 WHERE 子句。
    """
    cfg = load_game_mode_config()
    a = alias
    whens: list[str] = []
    for k, v in (cfg.get("queue_id_to_bucket") or {}).items():
        try:
            qid = int(k)
        except (TypeError, ValueError):
            continue
        if v not in MODE_BUCKETS:
            continue
        whens.append(f"WHEN {_sql_col(a, 'queue_id')} = {qid} THEN '{v}'")
    for k, v in (cfg.get("map_id_to_bucket") or {}).items():
        try:
            mid = int(k)
        except (TypeError, ValueError):
            continue
        if v not in MODE_BUCKETS:
            continue
        whens.append(f"WHEN {_sql_col(a, 'map_id')} = {mid} THEN '{v}'")
    for k, v in (cfg.get("game_mode_to_bucket") or {}).items():
        if v not in MODE_BUCKETS:
            continue
        gm = str(k).replace("'", "''").upper()
        whens.append(
            f"WHEN UPPER(COALESCE({_sql_col(a, 'game_mode')},'')) = '{gm}' THEN '{v}'"
        )
    default_b = str(cfg.get("default_bucket") or "other")
    if default_b not in MODE_BUCKETS:
        default_b = "other"
    if not whens:
        return f"'{default_b}'"
    return f"CASE {' '.join(whens)} ELSE '{default_b}' END"


def sql_mode_bucket_predicate(mode_bucket: str | None, alias: str = "") -> str:
    """返回形如 ``(CASE ...) = 'sr_like'`` 的谓词；mode=all 时返回空串。"""
    mb = normalize_mode_arg(mode_bucket)
    if mb == "all":
        return ""
    return f"({mode_bucket_sql_expr(alias)}) = '{mb}'"


def meta_response() -> dict[str, Any]:
    cfg = load_game_mode_config()
    return {
        "buckets": [
            {"id": "all", "label": MODE_BUCKET_LABELS["all"]},
            *[{"id": b, "label": MODE_BUCKET_LABELS[b]} for b in ("sr_like", "aram_like", "arena_like", "other")],
        ],
        "resolution_order": ["queue_id", "map_id", "game_mode"],
        "map_id_to_bucket": cfg.get("map_id_to_bucket") or {},
        "notes": {k: MODE_BUCKET_LABELS.get(k, k) for k in ("sr_like", "aram_like", "arena_like", "other")},
    }
