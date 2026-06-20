# -*- coding: utf-8 -*-
"""Random lane + champion draft helpers for party play."""

from __future__ import annotations

import json
import random
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from db import apply_sqlite_pragmas
from game_modes import sql_mode_bucket_predicate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATIC_POOL_PATH = PROJECT_ROOT / "database" / "champion_lane_pools.json"
DEFAULT_OPGG_STATS_PATH = PROJECT_ROOT / "database" / "champion_lane_opgg_stats.json"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "random_draft.json"

SR_CANONICAL_LANES = ("上单", "打野", "中单", "射手", "辅助")
VALID_SOURCES = frozenset({"static", "history"})
VALID_DRAFT_MODES = frozenset({"random", "handicap"})
OPGG_BASE_URL = "https://lol-api-champion.op.gg"
LOCAL_BASE_SCORE = 100.0
LOCAL_RANKING_SCORE = {0: 10.0, 1: 5.0, 2: 0.0, 3: -5.0, 4: -10.0}
LOCAL_MULTI_KILL_BONUS = {"triple": 5.0, "quadra": 10.0, "penta": 20.0}
LOCAL_CS_BONUS = ((10, 20.0), (9, 10.0), (8, 5.0))
LOCAL_CONTRIBUTION_BONUS = {
    "heavy": ((15, 40.0), (10, 20.0), (5, 10.0)),
    "light": ((15, 20.0), (10, 10.0), (5, 5.0)),
}
OPGG_POSITION_TO_LANE = {
    "TOP": "上单",
    "JUNGLE": "打野",
    "MID": "中单",
    "ADC": "射手",
    "SUPPORT": "辅助",
}


def _conn(db_path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(db_path, timeout=60.0)
    c.row_factory = sqlite3.Row
    apply_sqlite_pragmas(c)
    return c


def _normalize_source(source: str | None) -> str:
    s = str(source or "static").strip().lower()
    return s if s in VALID_SOURCES else "static"


def _normalize_draft_mode(draft_mode: str | None) -> str:
    s = str(draft_mode or "random").strip().lower()
    return s if s in VALID_DRAFT_MODES else "random"


def _normalize_ids(values: Any) -> list[int]:
    if not isinstance(values, list):
        return []
    out: list[int] = []
    seen: set[int] = set()
    for item in values:
        raw = item.get("champion_id") if isinstance(item, dict) else item
        try:
            cid = int(raw)
        except (TypeError, ValueError):
            continue
        if cid <= 0 or cid in seen:
            continue
        seen.add(cid)
        out.append(cid)
    return out


def normalize_custom_config(raw: dict[str, Any] | None) -> dict[str, dict[str, list[int]]]:
    """Keep only known lanes and positive champion ids."""
    raw = raw or {}
    normalized: dict[str, dict[str, list[int]]] = {"additions": {}, "bans": {}}
    for section in ("additions", "bans"):
        section_raw = raw.get(section) if isinstance(raw, dict) else {}
        if not isinstance(section_raw, dict):
            section_raw = {}
        for lane in SR_CANONICAL_LANES:
            normalized[section][lane] = _normalize_ids(section_raw.get(lane))
    return normalized


def load_custom_config(path: Path | None = None) -> dict[str, dict[str, list[int]]]:
    p = path or DEFAULT_CONFIG_PATH
    if not p.is_file():
        return normalize_custom_config({})
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return normalize_custom_config({})
    return normalize_custom_config(raw)


def save_custom_config(config: dict[str, Any], path: Path | None = None) -> dict[str, dict[str, list[int]]]:
    normalized = normalize_custom_config(config)
    p = path or DEFAULT_CONFIG_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return normalized


def load_champion_names(db_dir: Path) -> dict[int, str]:
    path = db_dir / "champions_zh_CN.json"
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    out: dict[int, str] = {}
    for k, v in raw.items():
        try:
            cid = int(k)
        except (TypeError, ValueError):
            continue
        out[cid] = str(v)
    return out


def load_static_lane_pools(path: Path | None = None) -> dict[str, list[int]]:
    p = path or DEFAULT_STATIC_POOL_PATH
    if not p.is_file():
        return {lane: [] for lane in SR_CANONICAL_LANES}
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {lane: _normalize_ids(raw.get(lane)) for lane in SR_CANONICAL_LANES}


def save_static_lane_pools(pools: dict[str, list[int]], path: Path | None = None) -> dict[str, list[int]]:
    normalized = {lane: _normalize_ids(pools.get(lane)) for lane in SR_CANONICAL_LANES}
    p = path or DEFAULT_STATIC_POOL_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return normalized


def load_opgg_lane_stats(path: Path | None = None) -> dict[str, dict[str, dict[str, float | int | None]]]:
    p = path or DEFAULT_OPGG_STATS_PATH
    if not p.is_file():
        return {lane: {} for lane in SR_CANONICAL_LANES}
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, dict[str, dict[str, float | int | None]]] = {lane: {} for lane in SR_CANONICAL_LANES}
    for lane in SR_CANONICAL_LANES:
        lane_raw = raw.get(lane)
        if not isinstance(lane_raw, dict):
            continue
        for raw_cid, raw_stats in lane_raw.items():
            try:
                cid = int(raw_cid)
            except (TypeError, ValueError):
                continue
            if cid <= 0 or not isinstance(raw_stats, dict):
                continue
            out[lane][str(cid)] = {
                "tier": _optional_int(raw_stats.get("tier")),
                "rank": _optional_int(raw_stats.get("rank")),
                "pick_rate": _optional_float(raw_stats.get("pick_rate")),
                "role_rate": _optional_float(raw_stats.get("role_rate")),
            }
    return out


def save_opgg_lane_stats(
    stats: dict[str, dict[str, dict[str, Any]]],
    path: Path | None = None,
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    normalized = load_opgg_lane_stats_from_raw(stats)
    p = path or DEFAULT_OPGG_STATS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return normalized


def load_opgg_lane_stats_from_raw(
    raw: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    out: dict[str, dict[str, dict[str, float | int | None]]] = {lane: {} for lane in SR_CANONICAL_LANES}
    if not isinstance(raw, dict):
        return out
    for lane in SR_CANONICAL_LANES:
        lane_raw = raw.get(lane)
        if not isinstance(lane_raw, dict):
            continue
        for raw_cid, raw_stats in lane_raw.items():
            try:
                cid = int(raw_cid)
            except (TypeError, ValueError):
                continue
            if cid <= 0 or not isinstance(raw_stats, dict):
                continue
            out[lane][str(cid)] = {
                "tier": _optional_int(raw_stats.get("tier")),
                "rank": _optional_int(raw_stats.get("rank")),
                "pick_rate": _optional_float(raw_stats.get("pick_rate")),
                "role_rate": _optional_float(raw_stats.get("role_rate")),
            }
    return out


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_static_lane_pools_from_opgg_summary(
    summary: dict[str, Any],
    *,
    min_pick_rate: float = 0.0005,
    min_role_rate: float = 0.10,
) -> dict[str, list[int]]:
    pools_with_rates, _stats = _opgg_summary_candidates(
        summary,
        min_pick_rate=min_pick_rate,
        min_role_rate=min_role_rate,
    )
    pools: dict[str, list[int]] = {}
    for lane in SR_CANONICAL_LANES:
        seen: set[int] = set()
        ids: list[int] = []
        for _rate, cid in sorted(pools_with_rates[lane], key=lambda x: (-x[0], x[1])):
            if cid not in seen:
                seen.add(cid)
                ids.append(cid)
        pools[lane] = ids
    return pools


def build_opgg_lane_stats_from_summary(
    summary: dict[str, Any],
    *,
    min_pick_rate: float = 0.0005,
    min_role_rate: float = 0.10,
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    _pools_with_rates, stats = _opgg_summary_candidates(
        summary,
        min_pick_rate=min_pick_rate,
        min_role_rate=min_role_rate,
    )
    return load_opgg_lane_stats_from_raw(stats)


def _opgg_summary_candidates(
    summary: dict[str, Any],
    *,
    min_pick_rate: float,
    min_role_rate: float,
) -> tuple[dict[str, list[tuple[float, int]]], dict[str, dict[str, dict[str, Any]]]]:
    pools_with_rates: dict[str, list[tuple[float, int]]] = {lane: [] for lane in SR_CANONICAL_LANES}
    lane_stats: dict[str, dict[str, dict[str, Any]]] = {lane: {} for lane in SR_CANONICAL_LANES}
    for item in summary.get("data", []) if isinstance(summary, dict) else []:
        if not isinstance(item, dict):
            continue
        try:
            cid = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if cid <= 0:
            continue
        positions = item.get("positions")
        if not isinstance(positions, list):
            continue
        for position in positions:
            if not isinstance(position, dict):
                continue
            lane = OPGG_POSITION_TO_LANE.get(str(position.get("name") or "").upper())
            if lane is None:
                continue
            stats = position.get("stats")
            if not isinstance(stats, dict):
                continue
            try:
                pick_rate = float(stats.get("pick_rate") or 0)
                role_rate = float(stats.get("role_rate") or 0)
            except (TypeError, ValueError):
                continue
            if pick_rate >= min_pick_rate or role_rate >= min_role_rate:
                pools_with_rates[lane].append((pick_rate, cid))
                tier_data = stats.get("tier_data") if isinstance(stats.get("tier_data"), dict) else {}
                lane_stats[lane][str(cid)] = {
                    "tier": tier_data.get("tier"),
                    "rank": tier_data.get("rank"),
                    "pick_rate": pick_rate,
                    "role_rate": role_rate,
                }
    return pools_with_rates, lane_stats


def _fetch_json(url: str, *, timeout_seconds: float = 15.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        return json.load(resp)


def update_static_lane_pools_from_opgg(
    *,
    region: str = "global",
    mode: str = "ranked",
    tier: str = "platinum_plus",
    version: str | None = None,
    min_pick_rate: float = 0.0005,
    min_role_rate: float = 0.10,
    path: Path | None = None,
    stats_path: Path | None = None,
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    region = str(region or "global").strip().lower()
    mode = str(mode or "ranked").strip().lower()
    tier = str(tier or "platinum_plus").strip().lower()
    version = str(version).strip() if version else None

    if not version:
        versions_url = f"{OPGG_BASE_URL}/api/{urllib.parse.quote(region)}/champions/{urllib.parse.quote(mode)}/versions"
        versions = _fetch_json(versions_url, timeout_seconds=timeout_seconds)
        data = versions.get("data") if isinstance(versions, dict) else None
        if isinstance(data, list) and data:
            version = str(data[0])

    params = {"tier": tier}
    if version:
        params["version"] = version
    query = urllib.parse.urlencode(params)
    summary_url = f"{OPGG_BASE_URL}/api/{urllib.parse.quote(region)}/champions/{urllib.parse.quote(mode)}?{query}"
    summary = _fetch_json(summary_url, timeout_seconds=timeout_seconds)
    pools = build_static_lane_pools_from_opgg_summary(
        summary,
        min_pick_rate=min_pick_rate,
        min_role_rate=min_role_rate,
    )
    lane_stats = build_opgg_lane_stats_from_summary(
        summary,
        min_pick_rate=min_pick_rate,
        min_role_rate=min_role_rate,
    )
    saved = save_static_lane_pools(pools, path=path)
    saved_stats = save_opgg_lane_stats(lane_stats, path=stats_path)
    meta = summary.get("meta") if isinstance(summary, dict) and isinstance(summary.get("meta"), dict) else {}
    return {
        "region": region,
        "mode": mode,
        "tier": tier,
        "version": meta.get("version") or version,
        "min_pick_rate": min_pick_rate,
        "min_role_rate": min_role_rate,
        "pool_sizes": {lane: len(saved.get(lane, [])) for lane in SR_CANONICAL_LANES},
        "opgg_stats_sizes": {lane: len(saved_stats.get(lane, {})) for lane in SR_CANONICAL_LANES},
        "pools": saved,
    }


def all_champions(champion_names: dict[int, str]) -> list[dict[str, Any]]:
    rows = [{"champion_id": cid, "champion_name": name} for cid, name in champion_names.items()]
    rows.sort(key=lambda x: (x["champion_name"], x["champion_id"]))
    return rows


def _champion_row(
    champion_id: int,
    champion_names: dict[int, str],
    games: int | None = None,
    *,
    opgg_stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "champion_id": int(champion_id),
        "champion_name": champion_names.get(int(champion_id), f"英雄{int(champion_id)}"),
    }
    if games is not None:
        row["games"] = int(games)
    if opgg_stats:
        tier = _optional_int(opgg_stats.get("tier"))
        rank = _optional_int(opgg_stats.get("rank"))
        pick_rate = _optional_float(opgg_stats.get("pick_rate"))
        role_rate = _optional_float(opgg_stats.get("role_rate"))
        if tier is not None:
            row["tier"] = tier
        if rank is not None:
            row["tier_rank"] = rank
        if pick_rate is not None:
            row["pick_rate"] = pick_rate
        if role_rate is not None:
            row["role_rate"] = role_rate
    return row


def _history_lane_pools(
    db_path: Path,
    champion_names: dict[int, str],
    *,
    opgg_lane_stats: dict[str, dict[str, dict[str, float | int | None]]] | None = None,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, list[dict[str, Any]]]:
    clauses = [
        "d.lane_cn IN (" + ",".join("?" * len(SR_CANONICAL_LANES)) + ")",
        sql_mode_bucket_predicate("sr_like", "b"),
    ]
    params: list[Any] = list(SR_CANONICAL_LANES)
    if not include_ephemeral:
        clauses.append("COALESCE(b.ephemeral, 0) = 0")
    if game_creation_from is not None:
        clauses.append("b.game_creation >= ?")
        params.append(int(game_creation_from))
    if game_creation_to is not None:
        clauses.append("b.game_creation <= ?")
        params.append(int(game_creation_to))

    sql = f"""
    SELECT d.lane_cn AS lane, d.champion_id, MAX(d.champion_name) AS champion_name, COUNT(*) AS games
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id
    JOIN user u ON u.puuid = d.puuid
    WHERE {" AND ".join(clauses)}
    GROUP BY d.lane_cn, d.champion_id
    ORDER BY d.lane_cn, games DESC, champion_name
    """
    pools: dict[str, list[dict[str, Any]]] = {lane: [] for lane in SR_CANONICAL_LANES}
    conn = _conn(db_path)
    try:
        for row in conn.execute(sql, params).fetchall():
            lane = str(row["lane"] or "").strip()
            if lane not in pools:
                continue
            cid = int(row["champion_id"])
            name = str(row["champion_name"] or "").strip()
            names = {**champion_names, cid: name or champion_names.get(cid, f"英雄{cid}")}
            pools[lane].append(
                _champion_row(
                    cid,
                    names,
                    int(row["games"]),
                    opgg_stats=(opgg_lane_stats or {}).get(lane, {}).get(str(cid)),
                )
            )
    finally:
        conn.close()
    return pools


def build_lane_pools(
    db_path: Path,
    *,
    source: str = "static",
    champion_names: dict[int, str] | None = None,
    static_pools: dict[str, list[int]] | None = None,
    custom_config: dict[str, Any] | None = None,
    include_custom_additions: bool = True,
    include_custom_bans: bool = True,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Build final per-lane candidate pools after optional custom additions and bans."""
    source = _normalize_source(source)
    champion_names = champion_names or load_champion_names(db_path.parent)
    custom = normalize_custom_config(custom_config)
    opgg_lane_stats = load_opgg_lane_stats()

    if source == "history":
        pools = _history_lane_pools(
            db_path,
            champion_names,
            opgg_lane_stats=opgg_lane_stats,
            include_ephemeral=include_ephemeral,
            game_creation_from=game_creation_from,
            game_creation_to=game_creation_to,
        )
        static = static_pools if static_pools is not None else load_static_lane_pools()
        for lane in SR_CANONICAL_LANES:
            allowed = set(_normalize_ids(static.get(lane)))
            pools[lane] = [
                row
                for row in pools.get(lane, [])
                if int(row["champion_id"]) in allowed
            ]
    else:
        static = static_pools if static_pools is not None else load_static_lane_pools()
        pools = {
            lane: [
                _champion_row(
                    cid,
                    champion_names,
                    opgg_stats=opgg_lane_stats.get(lane, {}).get(str(cid)),
                )
                for cid in _normalize_ids(static.get(lane))
            ]
            for lane in SR_CANONICAL_LANES
        }

    for lane in SR_CANONICAL_LANES:
        by_id: dict[int, dict[str, Any]] = {}
        for row in pools.get(lane, []):
            cid = int(row["champion_id"])
            by_id.setdefault(cid, row)

        if include_custom_additions:
            for cid in custom["additions"].get(lane, []):
                by_id.setdefault(
                    cid,
                    _champion_row(
                        cid,
                        champion_names,
                        opgg_stats=opgg_lane_stats.get(lane, {}).get(str(cid)),
                    ),
                )

        if include_custom_bans:
            for cid in custom["bans"].get(lane, []):
                by_id.pop(cid, None)

        pools[lane] = list(by_id.values())

    return pools


def _load_players(db_path: Path, player_ids: list[int] | None) -> list[dict[str, Any]]:
    conn = _conn(db_path)
    try:
        rows = [dict(r) for r in conn.execute("SELECT id, display_name FROM user ORDER BY id").fetchall()]
    finally:
        conn.close()
    by_id = {int(r["id"]): r for r in rows}
    if player_ids:
        players = [by_id[int(uid)] for uid in player_ids if int(uid) in by_id]
    else:
        players = rows[:5]
    return [{"user_id": int(p["id"]), "display_name": str(p["display_name"])} for p in players]


def _recent_player_performance(
    db_path: Path,
    user_ids: list[int],
    *,
    include_ephemeral: bool = False,
) -> dict[int, dict[str, Any]]:
    if not user_ids:
        return {}
    placeholders = ",".join("?" * len(user_ids))
    clauses = [f"d.user_row_id IN ({placeholders})"]
    params: list[Any] = [int(uid) for uid in user_ids]
    if not include_ephemeral:
        clauses.append("COALESCE(b.ephemeral, 0) = 0")
    sql = f"""
    SELECT b.id AS battle_id, b.game_id, b.game_creation, b.game_duration
    FROM battle b
    JOIN battle_detail d ON d.battle_id = b.id
    WHERE {" AND ".join(clauses)}
    GROUP BY b.id
    ORDER BY b.game_creation DESC, b.id DESC
    LIMIT 1
    """
    conn = _conn(db_path)
    try:
        battle = conn.execute(sql, params).fetchone()
        if not battle:
            return {}
        rows = conn.execute(
            """
            SELECT d.id AS detail_id, d.user_row_id,
                   COALESCE(u.display_name, d.summoner_display, d.puuid) AS display_name,
                   d.team_id, d.lane_cn,
                   d.kills, d.deaths, d.assists, d.win,
                   d.gold_earned, d.cs, d.vision_score, d.total_damage, d.kill_participation,
                   d.total_player_score, d.total_score_rank, d.stats_json
            FROM battle_detail d
            LEFT JOIN user u ON u.id = d.user_row_id
            WHERE d.battle_id = ?
            """,
            [int(battle["battle_id"])],
        ).fetchall()
    finally:
        conn.close()

    ranked = []
    used_local_score = False
    selected = {int(uid) for uid in user_ids}
    battle_rows = list(rows)
    for row in rows:
        if row["user_row_id"] is None or int(row["user_row_id"]) not in selected:
            continue
        raw_score = row["total_player_score"]
        rank = row["total_score_rank"]
        try:
            official_score = float(raw_score or 0)
        except (TypeError, ValueError):
            official_score = 0.0
        if official_score > 0:
            score_value = official_score
            score_source = "official"
        else:
            score_value = _local_recent_performance_score(
                row,
                battle_rows,
                game_duration=int(battle["game_duration"] or 0),
            )
            score_source = "local"
            used_local_score = True
        rank_value = int(rank) if rank is not None else 999999
        ranked.append(
            (
                int(row["user_row_id"]),
                str(row["display_name"]),
                score_value,
                rank_value,
                score_source,
            )
        )
    ranked.sort(key=lambda x: (-x[2], x[3], x[1]))
    return {
        user_id: {
            "performance_rank": index,
            "display_name": display_name,
            "score": score,
            "score_rank": score_rank,
            "score_source": score_source,
            "used_local_score": used_local_score,
            "battle_id": int(battle["battle_id"]),
            "game_id": int(battle["game_id"]),
        }
        for index, (user_id, display_name, score, score_rank, score_source) in enumerate(ranked)
    }


def _local_recent_performance_score(
    row: sqlite3.Row,
    battle_rows: list[sqlite3.Row],
    *,
    game_duration: int,
) -> float:
    """本地表现分，参考 hh-lol-prophet 的单场评分规则。"""
    team_id = int(row["team_id"] or -1)
    mates = [r for r in battle_rows if int(r["team_id"] or -2) == team_id]
    if not mates:
        mates = [row]

    def no_zero(n: float) -> float:
        return 1.0 if n == 0 else n

    def num(r: sqlite3.Row, key: str) -> float:
        try:
            return float(r[key] or 0)
        except (KeyError, TypeError, ValueError):
            return 0.0

    def stats(r: sqlite3.Row) -> dict[str, Any]:
        raw = r["stats_json"] if "stats_json" in r.keys() else ""
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def stat_num(r: sqlite3.Row, key: str) -> float:
        try:
            return float(stats(r).get(key) or 0)
        except (TypeError, ValueError):
            return 0.0

    my_detail_id = int(row["detail_id"])

    def rank(sorted_rows: list[sqlite3.Row]) -> int:
        for i, r in enumerate(sorted_rows):
            if int(r["detail_id"]) == my_detail_id:
                return i
        return len(sorted_rows)

    def rank_score(rank_index: int) -> float:
        return LOCAL_RANKING_SCORE.get(rank_index, 0.0)

    def add_contribution(heavy: bool, count: float) -> float:
        table = LOCAL_CONTRIBUTION_BONUS["heavy" if heavy else "light"]
        for threshold, bonus in table:
            if count > threshold:
                return bonus
        return 0.0

    kills = num(row, "kills")
    deaths = num(row, "deaths")
    assists = num(row, "assists")
    ka = kills + assists
    total_kills = sum(num(r, "kills") for r in mates)
    total_assists = sum(num(r, "assists") for r in mates)
    total_damage = sum(num(r, "total_damage") for r in mates)

    kpr_rank = rank(
        sorted(
            mates,
            key=lambda r: (-(num(r, "kills") + num(r, "assists")), num(r, "deaths")),
        )
    )
    gold_rank = rank(sorted(mates, key=lambda r: -num(r, "gold_earned")))
    damage_rank = rank(sorted(mates, key=lambda r: -num(r, "total_damage")))
    vision_rank = rank(sorted(mates, key=lambda r: -num(r, "vision_score")))

    kill_share = kills / no_zero(total_kills)
    damage_share = num(row, "total_damage") / no_zero(total_damage)
    assist_share = assists / no_zero(total_assists)
    is_support = str(row["lane_cn"] or "") == "辅助" or str(
        stats(row).get("individualPosition") or stats(row).get("teamPosition") or ""
    ).upper() == "UTILITY"

    duration_minutes = max(float(game_duration or 0), 1.0) / 60.0
    total_cs = num(row, "cs") + stat_num(row, "neutralMinionsKilled")
    cs_per_min = total_cs / duration_minutes
    member_count = len(mates)
    kpr = ka / no_zero(total_kills)
    kda = ka / no_zero(deaths)
    st = stats(row)

    score = LOCAL_BASE_SCORE
    if st.get("firstBloodKill"):
        score += 10.0
    if st.get("firstBloodAssist"):
        score += 5.0
    score += LOCAL_MULTI_KILL_BONUS["triple"] if stat_num(row, "tripleKills") > 0 else 0.0
    score += LOCAL_MULTI_KILL_BONUS["quadra"] if stat_num(row, "quadraKills") > 0 else 0.0
    score += LOCAL_MULTI_KILL_BONUS["penta"] if stat_num(row, "pentaKills") > 0 else 0.0

    score += rank_score(kpr_rank)
    if (gold_rank <= 1) if is_support else True:
        score += rank_score(gold_rank)
    if damage_rank <= 1:
        score += rank_score(damage_rank)
    if vision_rank <= 1:
        score += rank_score(vision_rank)

    score += add_contribution(True, kills) if kill_share > 0.5 else add_contribution(False, kills) if kill_share > 0.35 else 0.0
    score += add_contribution(True, assists) if assist_share > 0.5 else add_contribution(False, assists) if assist_share > 0.35 else 0.0
    score += add_contribution(True, kills) if damage_share > 0.5 else add_contribution(False, kills) if damage_share > 0.35 else 0.0

    for threshold, bonus in LOCAL_CS_BONUS:
        if cs_per_min >= threshold:
            score += bonus
            break

    score += kda + ((kills - deaths) / no_zero(float(member_count))) * kpr
    return round(max(0.0, score), 2)


def _opgg_strength_key(
    row: dict[str, Any],
    lane: str,
    opgg_lane_stats: dict[str, dict[str, dict[str, Any]]],
) -> tuple[int, int, float, int]:
    cid = int(row["champion_id"])
    stats = opgg_lane_stats.get(lane, {}).get(str(cid), {})
    tier = _optional_int(stats.get("tier"))
    rank = _optional_int(stats.get("rank"))
    pick_rate = _optional_float(stats.get("pick_rate")) or 0.0
    return (
        tier if tier is not None else 99,
        rank if rank is not None else 999999,
        -pick_rate,
        cid,
    )


def _handicap_candidate_pool(
    pool: list[dict[str, Any]],
    lane: str,
    player: dict[str, Any],
    performance: dict[int, dict[str, Any]],
    *,
    player_count: int,
    pick_count: int,
    opgg_lane_stats: dict[str, dict[str, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    perf = performance.get(int(player["user_id"]))
    if not perf or len(pool) <= pick_count:
        return pool, perf
    sorted_pool = sorted(pool, key=lambda row: _opgg_strength_key(row, lane, opgg_lane_stats))
    window = min(len(sorted_pool), max(pick_count, (len(sorted_pool) + max(1, player_count) - 1) // max(1, player_count)))
    if player_count <= 1:
        start = len(sorted_pool) - window
    else:
        rank = min(max(int(perf["performance_rank"]), 0), player_count - 1)
        start = round((len(sorted_pool) - window) * (player_count - 1 - rank) / (player_count - 1))
    start = max(0, min(start, len(sorted_pool) - window))
    return sorted_pool[start : start + window], perf


def roll_random_draft(
    db_path: Path,
    *,
    source: str = "static",
    player_ids: list[int] | None = None,
    pick_count: int = 3,
    champion_names: dict[int, str] | None = None,
    static_pools: dict[str, list[int]] | None = None,
    custom_config: dict[str, Any] | None = None,
    include_custom_additions: bool = True,
    include_custom_bans: bool = True,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
    draft_mode: str = "random",
    opgg_lane_stats: dict[str, dict[str, dict[str, Any]]] | None = None,
    rng: random.Random | random.SystemRandom | None = None,
) -> dict[str, Any]:
    source = _normalize_source(source)
    draft_mode = _normalize_draft_mode(draft_mode)
    pick_count = max(1, min(10, int(pick_count or 3)))
    rng = rng or random.SystemRandom()
    players = _load_players(db_path, player_ids)
    if not players:
        raise ValueError("请先选择至少 1 名玩家")
    if len(players) > len(SR_CANONICAL_LANES):
        raise ValueError("随机分路最多支持 5 名玩家")

    pools = build_lane_pools(
        db_path,
        source=source,
        champion_names=champion_names,
        static_pools=static_pools,
        custom_config=custom_config,
        include_custom_additions=include_custom_additions,
        include_custom_bans=include_custom_bans,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )

    lanes = list(SR_CANONICAL_LANES)
    rng.shuffle(lanes)
    shuffled_players = list(players)
    rng.shuffle(shuffled_players)

    assignments: list[dict[str, Any]] = []
    notes: list[str] = []
    performance: dict[int, dict[str, Any]] = {}
    if draft_mode == "handicap":
        opgg_lane_stats = (
            load_opgg_lane_stats_from_raw(opgg_lane_stats)
            if opgg_lane_stats is not None
            else load_opgg_lane_stats()
        )
        performance = _recent_player_performance(
            db_path,
            [int(p["user_id"]) for p in players],
            include_ephemeral=include_ephemeral,
        )
        if performance:
            names = [
                f"{v['display_name']}({v['score']:.1f})"
                for _uid, v in sorted(performance.items(), key=lambda x: int(x[1]["performance_rank"]))
            ]
            score_label = (
                "本地表现分"
                if any(v.get("used_local_score") for v in performance.values())
                else "客户端评分"
            )
            notes.append(
                f"让高手模式：按上一把{score_label}分配强弱英雄层，上一把表现越好越偏向弱英雄。排序："
                + " > ".join(names)
            )
        else:
            notes.append("让高手模式：未找到选中玩家上一把战绩，已按普通随机处理。")
    if len(players) < len(SR_CANONICAL_LANES):
        notes.append(f"当前只选择了 {len(players)} 名玩家，仅分配前 {len(players)} 条随机位置。")

    for player, lane in zip(shuffled_players, lanes):
        pool = pools.get(lane, [])
        used_pool = pool
        perf = None
        if draft_mode == "handicap":
            used_pool, perf = _handicap_candidate_pool(
                pool,
                lane,
                player,
                performance,
                player_count=len(performance) or len(players),
                pick_count=pick_count,
                opgg_lane_stats=opgg_lane_stats or {},
            )
        take = min(len(pool), pick_count)
        picks = rng.sample(used_pool, take) if take else []
        if len(pool) < pick_count:
            notes.append(f"{lane} 候选池只有 {len(pool)} 个英雄，少于本次需要的 {pick_count} 个。")
        assignment = {**player, "lane": lane, "champions": picks}
        if perf:
            assignment["handicap"] = {
                "performance_rank": int(perf["performance_rank"]),
                "score": perf["score"],
                "candidate_pool_size": len(used_pool),
            }
        assignments.append(assignment)

    return {
        "source": source,
        "draft_mode": draft_mode,
        "pick_count": pick_count,
        "lanes": list(SR_CANONICAL_LANES),
        "assignments": assignments,
        "notes": notes,
        "pool_sizes": {lane: len(pools.get(lane, [])) for lane in SR_CANONICAL_LANES},
    }
