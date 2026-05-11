# -*- coding: utf-8 -*-
"""战绩统计分析（只读 SQLite，返回 dict 供 Flask JSON 序列化）。"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from game_modes import MODE_BUCKET_LABELS, normalize_mode_arg, resolve_mode_bucket


def _conn(db_path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(db_path)
    return c


def _attach_buckets(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        df = df.copy()
        df["mode_bucket"] = pd.Series(dtype=str)
        return df
    out = df.copy()
    out["mode_bucket"] = [
        resolve_mode_bucket(r.get("map_id"), r.get("queue_id"), r.get("game_mode"))
        for _, r in out.iterrows()
    ]
    return out


def _scope_df(df: pd.DataFrame, mode_bucket: str) -> pd.DataFrame:
    mode_bucket = normalize_mode_arg(mode_bucket)
    if df.empty:
        return df
    if "mode_bucket" not in df.columns:
        df = _attach_buckets(df)
    if mode_bucket == "all":
        return df
    return df[df["mode_bucket"] == mode_bucket].copy()


def _battle_ephemeral_join(include_ephemeral: bool, alias: str = "b") -> str:
    """接在 JOIN battle <alias> ON ... = *.battle_id 同一条件末尾。"""
    if include_ephemeral:
        return ""
    return f" AND COALESCE({alias}.ephemeral, 0) = 0"


def _battle_table_persistent_filter(include_ephemeral: bool) -> str:
    """接在 FROM battle 后；默认只统计永久入库局。"""
    if include_ephemeral:
        return ""
    return " WHERE COALESCE(ephemeral, 0) = 0"


def _battle_join_time_sql(game_creation_from: int | None, game_creation_to: int | None, alias: str = "b") -> str:
    """接在 JOIN battle <alias> ON ... = *.battle_id 同一条件末尾（与 ephemeral 并列）。"""
    frag = ""
    if game_creation_from is not None:
        frag += f" AND {alias}.game_creation >= ?"
    if game_creation_to is not None:
        frag += f" AND {alias}.game_creation <= ?"
    return frag


def _battle_time_params(game_creation_from: int | None, game_creation_to: int | None) -> list[int]:
    p: list[int] = []
    if game_creation_from is not None:
        p.append(int(game_creation_from))
    if game_creation_to is not None:
        p.append(int(game_creation_to))
    return p


def _battle_table_time_where(
    include_ephemeral: bool,
    game_creation_from: int | None,
    game_creation_to: int | None,
) -> tuple[str, list[int]]:
    """用于 SELECT COUNT(*) FROM battle …（无表别名）。"""
    clauses: list[str] = []
    params: list[int] = []
    if not include_ephemeral:
        clauses.append("COALESCE(ephemeral, 0) = 0")
    if game_creation_from is not None:
        clauses.append("game_creation >= ?")
        params.append(int(game_creation_from))
    if game_creation_to is not None:
        clauses.append("game_creation <= ?")
        params.append(int(game_creation_to))
    if not clauses:
        return "", []
    return " WHERE " + " AND ".join(clauses), params


def _lane_block_for_scope(df_scoped: pd.DataFrame, mode_bucket: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """
    分路统计仅适用于召唤师峡谷。
    mode_bucket=all 时仅用 sr_like 子集；其它非 sr 单桶返回 None + 说明。
    """
    if df_scoped.empty:
        return [], "无样本"

    if mode_bucket == "all":
        sr = df_scoped[df_scoped["mode_bucket"] == "sr_like"]
        if sr.empty:
            return None, "当前筛选下无召唤师峡谷对局，不提供传统分路统计"
        lane_grp = sr.groupby("lane_cn")["total_player_score"].mean().sort_values(ascending=False)
        rank = [{"lane": k, "avg_score": round(float(v), 2)} for k, v in lane_grp.items()]
        return rank, "分路统计仅含召唤师峡谷场次"

    if mode_bucket == "sr_like":
        lane_grp = df_scoped.groupby("lane_cn")["total_player_score"].mean().sort_values(ascending=False)
        rank = [{"lane": k, "avg_score": round(float(v), 2)} for k, v in lane_grp.items()]
        return rank, None

    return None, "no_traditional_lanes（大乱斗/斗魂等无三路分路，勿用峡谷分路叙事）"


def personal_stats(
    db_path: Path,
    user_id: int,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """单玩家基础统计 + MVP + 位置评分（分路仅峡谷）。include_ephemeral=True 时含会话缓存局。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.id, d.battle_id, d.user_row_id, d.puuid, d.summoner_display,
           d.champion_id, d.champion_name, d.team_id, d.lane_cn,
           d.kills, d.deaths, d.assists, d.gold_earned, d.cs, d.win,
           d.vision_score, d.total_damage, d.total_player_score, d.total_score_rank,
           d.team_kills, d.kill_participation, d.is_mvp_approx,
           b.game_creation, b.queue_id, b.map_id, b.game_mode, b.game_duration
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    """
    qparams = tuple(tp) + (user_id,) if tp else (user_id,)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {
            "user_id": user_id,
            "games": 0,
            "mode_bucket": mode_bucket,
            "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
            "message": "暂无与该玩家关联的战绩（请先同步且确保绑定正确）",
        }

    df = _attach_buckets(df)
    df_f = _scope_df(df, mode_bucket)
    if df_f.empty:
        return {
            "user_id": user_id,
            "games": 0,
            "mode_bucket": mode_bucket,
            "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法分类下暂无样本，请换「全部」或其它模式",
        }

    games = len(df_f)
    wins = int(df_f["win"].sum())
    losses = games - wins
    wr = round(wins / games * 100, 2) if games else 0.0
    avg_k = round(df_f["kills"].mean(), 2)
    avg_d = round(df_f["deaths"].mean(), 2)
    avg_a = round(df_f["assists"].mean(), 2)
    kda = round((avg_k + avg_a) / max(avg_d, 0.01), 2)

    mvp = int(df_f["is_mvp_approx"].sum())
    mvp_rate = round(mvp / games * 100, 2) if games else 0.0
    loss_df = df_f[df_f["win"] == 0]
    loss_mvp = int(((loss_df["is_mvp_approx"] == 1)).sum()) if not loss_df.empty else 0

    lane_rank, lane_note = _lane_block_for_scope(df, mode_bucket)

    win_df = df_f[df_f["win"] == 1]
    lay_win = 0
    if not win_df.empty:
        median_kp = win_df["kill_participation"].median()
        lay_win = int(((win_df["kill_participation"] < median_kp) & (win_df["is_mvp_approx"] == 0)).sum())

    out: dict[str, Any] = {
        "user_id": user_id,
        "games": games,
        "wins": wins,
        "losses": losses,
        "win_rate": wr,
        "avg_kills": avg_k,
        "avg_deaths": avg_d,
        "avg_assists": avg_a,
        "avg_kda": kda,
        "mvp_count": mvp,
        "mvp_rate": mvp_rate,
        "loss_side_mvp_count": loss_mvp,
        "lane_avg_score_rank": lane_rank,
        "lane_avg_score_rank_note": lane_note,
        "fun_lay_wins": lay_win,
        "avg_kill_participation": round(float(df_f["kill_participation"].mean()) * 100, 2),
        "avg_vision_score": round(float(df_f["vision_score"].mean()), 2),
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }
    return out


def _parse_damage_taken_from_stats_json(raw: Any) -> float:
    """participant.stats.totalDamageTaken；无 stats_json 时为 0。"""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return 0.0
    if isinstance(raw, dict):
        return float(raw.get("totalDamageTaken") or 0)
    try:
        d = json.loads(str(raw))
        return float(d.get("totalDamageTaken") or 0)
    except Exception:
        return 0.0


# kind -> (列名, 是否高值靠前, 小数位)
_RANKING_AVG_KINDS: dict[str, tuple[str, bool, int]] = {
    "avg_damage": ("total_damage", True, 1),
    "avg_gold": ("gold_earned", True, 1),
    "avg_damage_taken": ("damage_taken", True, 1),
    "avg_kills": ("kills", True, 2),
    "avg_deaths": ("deaths", False, 2),
    "avg_assists": ("assists", True, 2),
}


def rankings(
    db_path: Path,
    kind: str = "winrate",
    limit: int = 20,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """队内排行：胜率 / MVP / KDA / 场均伤害·金钱·承伤·击杀·死亡·助攻 等。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT u.id as user_id, u.display_name,
           d.kills, d.deaths, d.assists, d.win, d.is_mvp_approx,
           d.total_damage, d.gold_earned, d.stats_json,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=tuple(tp) if tp else None)
    if df.empty:
        return {
            "kind": kind,
            "rows": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "kind": kind,
            "rows": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = df.copy()
    df["damage_taken"] = df["stats_json"].map(_parse_damage_taken_from_stats_json)

    grp = df.groupby(["user_id", "display_name"])
    rows: list[dict[str, Any]] = []

    if kind == "mvp":
        for (uid, name), g in grp:
            games = len(g)
            mvps = int(g["is_mvp_approx"].sum())
            rows.append(
                {
                    "user_id": int(uid),
                    "display_name": name,
                    "games": games,
                    "mvp_count": mvps,
                    "mvp_rate": round(mvps / games * 100, 2) if games else 0,
                }
            )
        rows.sort(key=lambda x: (x["mvp_count"], x["mvp_rate"]), reverse=True)
    elif kind == "kda":
        for (uid, name), g in grp:
            games = len(g)
            ak = g["kills"].mean()
            ad = max(g["deaths"].mean(), 0.01)
            aa = g["assists"].mean()
            kda = (ak + aa) / ad
            rows.append(
                {
                    "user_id": int(uid),
                    "display_name": name,
                    "games": games,
                    "avg_kda": round(float(kda), 2),
                }
            )
        rows.sort(key=lambda x: x["avg_kda"], reverse=True)
    elif kind in _RANKING_AVG_KINDS:
        col, high_first, digits = _RANKING_AVG_KINDS[kind]
        for (uid, name), g in grp:
            games = len(g)
            val = float(g[col].mean())
            rows.append(
                {
                    "user_id": int(uid),
                    "display_name": name,
                    "games": games,
                    "avg_value": round(val, digits),
                }
            )
        rows.sort(key=lambda x: x["avg_value"], reverse=high_first)
    else:
        for (uid, name), g in grp:
            games = len(g)
            w = int(g["win"].sum())
            rows.append(
                {
                    "user_id": int(uid),
                    "display_name": name,
                    "games": games,
                    "wins": w,
                    "win_rate": round(w / games * 100, 2) if games else 0,
                }
            )
        rows.sort(key=lambda x: (x["win_rate"], x["games"]), reverse=True)

    return {
        "kind": kind,
        "rows": rows[:limit],
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
    }


def hero_stats(
    db_path: Path,
    user_id: int,
    min_games: int = 3,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """英雄出场与胜率 + 场均伤害/经济/视野/CSPM（时长缺失则 CSPM 为 null）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.champion_id, d.champion_name, d.win,
           d.total_damage, d.gold_earned, d.vision_score, d.cs,
           b.game_duration, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    qparams = tuple(tp) + (user_id,) if tp else (user_id,)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {
            "user_id": user_id,
            "heroes": [],
            "best": None,
            "worst": None,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "user_id": user_id,
            "heroes": [],
            "best": None,
            "worst": None,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法分类下暂无样本",
        }

    grp = df.groupby(["champion_id", "champion_name"])
    heroes: list[dict[str, Any]] = []
    for (cid, cname), g in grp:
        n = len(g)
        w = int(g["win"].sum())
        dur = pd.to_numeric(g["game_duration"], errors="coerce").replace(0, pd.NA)
        mins = dur / 60.0
        cs_pm_f = (g["cs"].astype(float) / mins).replace([float("inf"), float("-inf")], pd.NA).dropna()
        cs_pm = float(cs_pm_f.mean()) if not cs_pm_f.empty else None
        heroes.append(
            {
                "champion_id": int(cid),
                "champion_name": cname,
                "games": n,
                "wins": w,
                "win_rate": round(w / n * 100, 2) if n else 0,
                "avg_total_damage": round(float(g["total_damage"].mean()), 1),
                "avg_gold": round(float(g["gold_earned"].mean()), 1),
                "avg_vision_score": round(float(g["vision_score"].mean()), 2),
                "avg_cspm": round(cs_pm, 2) if cs_pm is not None and not pd.isna(cs_pm) else None,
            }
        )
    heroes.sort(key=lambda x: x["games"], reverse=True)

    filtered = [h for h in heroes if h["games"] >= min_games]
    best = max(filtered, key=lambda x: (x["win_rate"], x["games"])) if filtered else None
    worst = min(filtered, key=lambda x: (x["win_rate"], -x["games"])) if filtered else None

    return {
        "user_id": user_id,
        "heroes": heroes,
        "best": best,
        "worst": worst,
        "mode_bucket": mode_bucket,
        "csp_note": "CSPM 依赖 game_duration（秒）；大乱斗/斗魂解读不同于峡谷。",
        "stats_include_ephemeral": include_ephemeral,
    }


def distinct_played_champions(
    db_path: Path,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> list[dict[str, Any]]:
    """
    已绑定玩家（JOIN user）在库中出现过的英雄列表，可按玩法大类筛选。
    用于下拉框；games 为该玩法下的出场次数合计。
    """
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.champion_id, d.champion_name,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    conn = _conn(db_path)
    df = pd.read_sql_query(sql, conn, params=tuple(tp) if tp else None)
    conn.close()
    if df.empty:
        return []

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return []

    rows: list[dict[str, Any]] = []
    for cid, g in df.groupby("champion_id", sort=False):
        vc = g["champion_name"].value_counts()
        cname = str(vc.index[0]) if len(vc) else str(g["champion_name"].iloc[0])
        rows.append({"champion_id": int(cid), "champion_name": cname, "games": int(len(g))})

    rows.sort(key=lambda x: (-x["games"], x["champion_name"]))
    return rows


def hero_player_breakdown(
    db_path: Path,
    champion_id: int,
    min_games: int = 1,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """
    指定英雄：每个已绑定玩家在该英雄上的汇总（场次、胜率、场均 KDA/伤害等）。
    """
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT u.id as user_id, u.display_name, u.game_name, u.tag_line,
           d.champion_id, d.champion_name, d.win,
           d.total_damage, d.gold_earned, d.vision_score, d.cs,
           d.kills, d.deaths, d.assists,
           b.game_duration, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    WHERE d.champion_id = ?
    """
    conn = _conn(db_path)
    qparams = tuple(tp) + (int(champion_id),) if tp else (int(champion_id),)
    df = pd.read_sql_query(sql, conn, params=qparams)
    conn.close()

    if df.empty:
        return {
            "champion_id": int(champion_id),
            "champion_name": None,
            "players": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "库中无该英雄的已绑定玩家战绩",
        }

    vc = df["champion_name"].value_counts()
    champion_name = str(vc.index[0]) if len(vc) else str(df["champion_name"].iloc[0])

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "champion_id": int(champion_id),
            "champion_name": champion_name,
            "players": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法分类下暂无该英雄样本",
        }

    vc2 = df["champion_name"].value_counts()
    champion_name = str(vc2.index[0]) if len(vc2) else champion_name

    players: list[dict[str, Any]] = []
    for uid, g in df.groupby("user_id", sort=False):
        n = len(g)
        if n < int(min_games):
            continue
        w = int(g["win"].sum())
        ak = float(g["kills"].mean())
        ad = float(g["deaths"].mean())
        aa = float(g["assists"].mean())
        kda = (ak + aa) / max(ad, 0.01)
        dur = pd.to_numeric(g["game_duration"], errors="coerce").replace(0, pd.NA)
        mins = dur / 60.0
        cs_pm_f = (g["cs"].astype(float) / mins).replace([float("inf"), float("-inf")], pd.NA).dropna()
        cs_pm = float(cs_pm_f.mean()) if not cs_pm_f.empty else None
        row_u = g.iloc[0]
        gn = row_u.get("game_name")
        tl = row_u.get("tag_line")
        dn = row_u.get("display_name")
        if pd.notna(gn) and str(gn).strip() and pd.notna(tl) and str(tl).strip():
            label = f"{str(gn).strip()}#{str(tl).strip()}"
        else:
            label = str(dn) if dn is not None else f"用户{int(uid)}"

        players.append(
            {
                "user_id": int(uid),
                "label": label,
                "games": n,
                "wins": w,
                "win_rate": round(w / n * 100, 2) if n else 0,
                "avg_kills": round(ak, 2),
                "avg_deaths": round(ad, 2),
                "avg_assists": round(aa, 2),
                "avg_kda": round(float(kda), 2),
                "avg_total_damage": round(float(g["total_damage"].mean()), 1),
                "avg_gold": round(float(g["gold_earned"].mean()), 1),
                "avg_vision_score": round(float(g["vision_score"].mean()), 2),
                "avg_cspm": round(cs_pm, 2) if cs_pm is not None and not pd.isna(cs_pm) else None,
            }
        )

    players.sort(key=lambda x: (-x["games"], -x["win_rate"], -x["avg_kda"]))

    return {
        "champion_id": int(champion_id),
        "champion_name": champion_name,
        "players": players,
        "mode_bucket": mode_bucket,
        "csp_note": "CSPM 依赖 game_duration（秒）。",
        "stats_include_ephemeral": include_ephemeral,
    }


def party_stats(
    db_path: Path,
    min_games: int = 5,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """
    开黑组合：每场、每支队伍只计一条——「该队本局全部已绑定队友」组成的集合。
    """
    mode_bucket = normalize_mode_arg(mode_bucket)
    conn = _conn(db_path)
    bw_suffix, bw_params = _battle_table_time_where(
        include_ephemeral, game_creation_from, game_creation_to
    )
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    total_battles_in_db = int(
        pd.read_sql_query(f"SELECT COUNT(*) AS c FROM battle{bw_suffix}", conn, params=bw_params)[
            "c"
        ].iloc[0]
    )
    battles_with_any_bound = int(
        pd.read_sql_query(
            f"""
            SELECT COUNT(DISTINCT d.battle_id) AS c
            FROM battle_detail d
            JOIN user u ON u.puuid = d.puuid
            JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
            """,
            conn,
            params=tuple(tp) if tp else None,
        )["c"].iloc[0]
    )

    sql = f"""
    SELECT b.game_id, b.id as battle_id, u.id as bound_user_id, d.team_id, d.win,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid
    """
    df = pd.read_sql_query(sql, conn, params=tuple(tp) if tp else None)
    conn.close()

    filtered_note = None
    if df.empty:
        return {
            "combinations": [],
            "best": None,
            "worst": None,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "reconciliation": _party_reconciliation_empty(total_battles_in_db, battles_with_any_bound),
        }

    df = _attach_buckets(df)
    if mode_bucket != "all":
        df = _scope_df(df, mode_bucket)
        filtered_note = f"已按玩法筛选 mode_bucket={mode_bucket}（娱乐图组队语义可能与峡谷不同）"

    if df.empty:
        return {
            "combinations": [],
            "best": None,
            "worst": None,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "filter_note": filtered_note,
            "reconciliation": _party_reconciliation_empty(total_battles_in_db, battles_with_any_bound),
        }

    uid_map = pd.read_sql_query("SELECT id, display_name FROM user", _conn(db_path))
    id_to_name = dict(zip(uid_map["id"], uid_map["display_name"]))

    combo_stats: dict[tuple[int, ...], list[int]] = defaultdict(lambda: [0, 0])
    battles_with_party_team: set[int] = set()

    for battle_id, g in df.groupby("battle_id"):
        for _, gt in g.groupby("team_id"):
            uids = sorted({int(x) for x in gt["bound_user_id"].dropna().unique()})
            if len(uids) < 2:
                continue
            battles_with_party_team.add(int(battle_id))
            win_flag = int(gt["win"].iloc[0])
            key = tuple(uids)
            combo_stats[key][1] += 1
            combo_stats[key][0] += win_flag

    sum_all_combo_games = sum(v[1] for v in combo_stats.values())

    out: list[dict[str, Any]] = []
    for comb, (w, n) in combo_stats.items():
        out.append(
            {
                "members": [{"user_id": i, "display_name": id_to_name.get(i, str(i))} for i in comb],
                "size": len(comb),
                "games": n,
                "wins": w,
                "win_rate": round(w / n * 100, 2) if n else 0,
            }
        )

    sum_from_all_combination_rows = sum(x["games"] for x in out)
    sum_combo_games_matches_list_sum = sum_from_all_combination_rows == sum_all_combo_games

    qualified = [x for x in out if x["games"] >= min_games]
    best = max(qualified, key=lambda x: (x["win_rate"], x["games"])) if qualified else None
    worst = min(qualified, key=lambda x: (x["win_rate"], -x["games"])) if qualified else None

    out.sort(key=lambda x: (x["win_rate"], x["games"]), reverse=True)
    shown = out[:80]
    sum_shown_games = sum(x["games"] for x in shown)

    recon_notes = list(_party_stats_reconciliation_notes())
    if include_ephemeral:
        recon_notes.insert(0, "本次查询 stats_include_ephemeral=已包含会话缓存局。")

    return {
        "combinations": shown,
        "best": best,
        "worst": worst,
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
        "filter_note": filtered_note,
        "reconciliation": {
            "total_battles_in_db": total_battles_in_db,
            "battles_with_any_bound_player": battles_with_any_bound,
            "distinct_battles_with_party_team_ge2": len(battles_with_party_team),
            "sum_of_all_combo_games": sum_all_combo_games,
            "sum_from_all_combination_rows": sum_from_all_combination_rows,
            "sum_combo_games_matches_list_sum": sum_combo_games_matches_list_sum,
            "combinations_total_distinct": len(combo_stats),
            "combinations_rows_returned": len(shown),
            "sum_games_in_returned_rows_only": sum_shown_games,
            "notes": recon_notes,
            "mode_filtered": mode_bucket != "all",
        },
    }


def _party_reconciliation_empty(total_battles: int, battles_bound: int) -> dict[str, Any]:
    return {
        "total_battles_in_db": total_battles,
        "battles_with_any_bound_player": battles_bound,
        "distinct_battles_with_party_team_ge2": 0,
        "sum_of_all_combo_games": 0,
        "sum_combo_games_matches_list_sum": True,
        "combinations_total_distinct": 0,
        "combinations_rows_returned": 0,
        "notes": _party_stats_reconciliation_notes(),
    }


def _party_stats_reconciliation_notes() -> list[str]:
    return [
        "total_battles_in_db：永久入库对局数（不含会话缓存局 ephemeral）。",
        "sum_of_all_combo_games：所有开黑组合行的 games 之和，等于「每场·每队伍」绑定玩家≥2 人的切片数；同一局若两边都满足，会计 2。",
        "distinct_battles_with_party_team_ge2：至少有一侧满足≥2 名绑定同队的不同对局数；通常 ≤ total_battles_in_db。",
        "若只把接口返回的前 N 行 games 相加，可能小于 sum_of_all_combo_games（接口最多返回 80 行组合）。",
        "battles_with_any_bound_player：detail 里出现过绑定玩家的不同对局数，与首页 bound_party_battles 口径一致。",
    ]


def overview(
    db_path: Path,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """首页总览：每场对局仅统计一行（避免多名绑定玩家重复计数）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    eph2 = _battle_ephemeral_join(include_ephemeral, "b2")
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tfrag2 = _battle_join_time_sql(game_creation_from, game_creation_to, "b2")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT b.game_creation, d.win, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid
    WHERE d.id = (
        SELECT MIN(d2.id) FROM battle_detail d2
        JOIN user u2 ON u2.puuid = d2.puuid
        JOIN battle b2 ON b2.id = d2.battle_id{eph2}{tfrag2}
        WHERE d2.battle_id = d.battle_id
    )
    ORDER BY b.game_creation ASC
    """
    conn_counts = _conn(db_path)
    ovp = tuple(tp + tp) if tp else None
    df = pd.read_sql_query(sql, conn_counts, params=ovp)
    bw_suffix, bw_params = _battle_table_time_where(
        include_ephemeral, game_creation_from, game_creation_to
    )
    battles = pd.read_sql_query(
        f"SELECT COUNT(*) as c FROM battle{bw_suffix}", conn_counts, params=bw_params
    )
    ephemeral_row = pd.read_sql_query(
        "SELECT COUNT(*) as c FROM battle WHERE COALESCE(ephemeral, 0) = 1", conn_counts
    )
    conn_counts.close()
    total_battles = int(battles["c"].iloc[0]) if not battles.empty else 0
    ephemeral_cached = int(ephemeral_row["c"].iloc[0]) if not ephemeral_row.empty else 0

    if df.empty:
        return {
            "total_battles_in_db": total_battles,
            "ephemeral_cached_battles": ephemeral_cached,
            "stats_include_ephemeral": include_ephemeral,
            "bound_party_battles": 0,
            "overall_win_rate": 0,
            "winrate_series": [],
            "mode_bucket": mode_bucket,
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)

    if df.empty:
        return {
            "total_battles_in_db": total_battles,
            "ephemeral_cached_battles": ephemeral_cached,
            "stats_include_ephemeral": include_ephemeral,
            "bound_party_battles": 0,
            "overall_win_rate": 0,
            "winrate_series": [],
            "mode_bucket": mode_bucket,
            "message": "该玩法分类下暂无绑定玩家样本",
        }

    games_cnt = len(df)
    wr = round(float(df["win"].mean()) * 100, 2)

    df = df.sort_values("game_creation")
    df["cum_wr"] = df["win"].expanding().mean() * 100
    series = [
        {"t": int(row["game_creation"]), "win_rate_cumulative": round(float(row["cum_wr"]), 2)}
        for _, row in df.iterrows()
    ]

    return {
        "total_battles_in_db": total_battles,
        "ephemeral_cached_battles": ephemeral_cached,
        "stats_include_ephemeral": include_ephemeral,
        "bound_party_battles": games_cnt,
        "overall_win_rate": wr,
        "winrate_series": series[-200:],
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
    }


def fun_extremes(
    db_path: Path,
    limit: int = 5,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """场均送头最多、参团率最低（绑定玩家）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT u.display_name, u.id as user_id,
           d.deaths, d.kill_participation,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=tuple(tp) if tp else None)
    if df.empty:
        return {
            "most_deaths_avg": [],
            "lowest_kp": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "most_deaths_avg": [],
            "lowest_kp": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    grp = df.groupby(["user_id", "display_name"])
    agg_rows: list[dict[str, Any]] = []
    for (uid, name), g in grp:
        if len(g) < 3:
            continue
        agg_rows.append(
            {
                "user_id": int(uid),
                "display_name": name,
                "ad": float(g["deaths"].mean()),
                "akp": float(g["kill_participation"].mean()),
            }
        )
    if not agg_rows:
        return {
            "most_deaths_avg": [],
            "lowest_kp": [],
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    grp2 = pd.DataFrame(agg_rows)
    deaths = grp2.sort_values("ad", ascending=False).head(limit)
    kp = grp2.sort_values("akp", ascending=True).head(limit)
    return {
        "most_deaths_avg": [
            {
                "user_id": int(row["user_id"]),
                "display_name": row["display_name"],
                "avg_deaths": round(float(row["ad"]), 2),
            }
            for _, row in deaths.iterrows()
        ],
        "lowest_kp": [
            {
                "user_id": int(row["user_id"]),
                "display_name": row["display_name"],
                "avg_kill_participation_pct": round(float(row["akp"]) * 100, 2),
            }
            for _, row in kp.iterrows()
        ],
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
    }


def personal_trends(
    db_path: Path,
    user_id: int,
    mode_bucket: str = "all",
    window: int = 20,
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """滑动窗口胜率（最后一窗）、连胜连败（按时间升序）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    window = max(1, min(int(window), 200))

    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.win, b.game_creation, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    ORDER BY b.game_creation ASC
    """
    qparams = tuple(tp) + (user_id,) if tp else (user_id,)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {"games": 0, "mode_bucket": mode_bucket, "stats_include_ephemeral": include_ephemeral}

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "games": 0,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法分类下暂无样本",
        }

    dfs = df.sort_values("game_creation").reset_index(drop=True)
    seq = dfs["win"].astype(int).tolist()
    n = len(seq)

    # 当前连胜/连败：从最近一局往前数
    last = seq[-1]
    cur = 0
    for i in range(n - 1, -1, -1):
        if seq[i] == last:
            cur += 1
        else:
            break
    current_streak = cur if last == 1 else -cur

    best_win = best_loss = run_w = run_l = 0
    for w in seq:
        if w == 1:
            run_w += 1
            run_l = 0
            best_win = max(best_win, run_w)
        else:
            run_l += 1
            run_w = 0
            best_loss = max(best_loss, run_l)

    tail = seq[-window:]
    rolling_wr = round(sum(tail) / len(tail) * 100, 2) if tail else 0.0

    roll_series: list[dict[str, Any]] = []
    for i in range(max(0, n - 80), n):
        lo = max(0, i - window + 1)
        chunk = seq[lo : i + 1]
        roll_series.append(
            {
                "index": i + 1,
                "t": int(dfs.iloc[i]["game_creation"]),
                "rolling_win_rate": round(sum(chunk) / len(chunk) * 100, 2),
            }
        )

    return {
        "user_id": user_id,
        "games": n,
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
        "window_games": window,
        "rolling_win_rate_last_window_pct": rolling_wr,
        "current_streak": current_streak,
        "best_win_streak": best_win,
        "worst_loss_streak": best_loss,
        "rolling_series_tail": roll_series,
        "stats_include_ephemeral": include_ephemeral,
    }


def duo_same_team_stats(
    db_path: Path,
    user_id_a: int,
    user_id_b: int,
    mode_bucket: str = "sr_like",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """两名绑定玩家同队场次/胜率；默认仅峡谷（双排语义）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)

    conn = _conn(db_path)
    ua = pd.read_sql_query("SELECT puuid FROM user WHERE id = ?", conn, params=(user_id_a,))
    ub = pd.read_sql_query("SELECT puuid FROM user WHERE id = ?", conn, params=(user_id_b,))
    conn.close()
    if ua.empty or ub.empty:
        return {"ok": False, "error": "user_id 不存在"}

    pa, pb = str(ua.iloc[0]["puuid"]), str(ub.iloc[0]["puuid"])
    if pa == pb:
        return {"ok": False, "error": "需要两名不同玩家"}

    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d1.win, b.map_id, b.queue_id, b.game_mode, b.game_creation
    FROM battle_detail d1
    JOIN battle_detail d2 ON d1.battle_id = d2.battle_id AND d1.team_id = d2.team_id
    JOIN battle b ON b.id = d1.battle_id{eph}{tfrag}
    WHERE d1.puuid = ? AND d2.puuid = ? AND d1.puuid != d2.puuid
    """
    qparams = tuple(tp) + (pa, pb) if tp else (pa, pb)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {
            "ok": True,
            "user_a": user_id_a,
            "user_b": user_id_b,
            "games": 0,
            "wins": 0,
            "win_rate": 0.0,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "ok": True,
            "user_a": user_id_a,
            "user_b": user_id_b,
            "games": 0,
            "wins": 0,
            "win_rate": 0.0,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法筛选下无共同场次",
        }

    g = len(df)
    w = int(df["win"].sum())
    return {
        "ok": True,
        "user_a": user_id_a,
        "user_b": user_id_b,
        "games": g,
        "wins": w,
        "losses": g - w,
        "win_rate": round(w / g * 100, 2) if g else 0.0,
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
        "note": "斗魂等模式下 team_id 语义可能与峡谷双排不同，结果仅供参考。",
    }
