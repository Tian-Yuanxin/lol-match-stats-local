# -*- coding: utf-8 -*-
"""战绩统计分析（只读 SQLite，返回 dict 供 Flask JSON 序列化）。"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from db import apply_sqlite_pragmas
from game_modes import MODE_BUCKET_LABELS, normalize_mode_arg, resolve_mode_bucket


def _conn(db_path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(db_path, timeout=60.0)
    apply_sqlite_pragmas(c)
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


def _person_scope_join(alias: str = "u") -> str:
    return (
        f"{alias}.puuid = d.puuid AND ("
        f"{alias}.id = ? OR ("
        f"{alias}.person_id IS NOT NULL AND "
        f"{alias}.person_id = (SELECT person_id FROM user WHERE id = ?)"
        f"))"
    )


def _person_scope_params(user_id: int) -> tuple[int, int]:
    return (int(user_id), int(user_id))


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


# 召唤师峡谷传统五路（分路统计/抢位等仅在此玩法有意义）
SR_CANONICAL_LANES = ("上单", "打野", "中单", "射手", "辅助")
SR_LANE_DISPLAY_ORDER = SR_CANONICAL_LANES + ("灵活", "未知")


def _filter_summoner_rift_df(df: pd.DataFrame) -> pd.DataFrame:
    """仅保留召唤师峡谷对局（map/queue 分桶为 sr_like）。"""
    if df.empty:
        return df
    if "mode_bucket" not in df.columns:
        df = _attach_buckets(df)
    return df[df["mode_bucket"] == "sr_like"].copy()


def _lane_sort_key(lane: str) -> int:
    lane = str(lane or "未知").strip() or "未知"
    try:
        return SR_LANE_DISPLAY_ORDER.index(lane)
    except ValueError:
        return len(SR_LANE_DISPLAY_ORDER)


def _summarize_lane_games(g: pd.DataFrame) -> dict[str, Any]:
    games = len(g)
    wins = int(g["win"].sum()) if games else 0
    avg_k = float(g["kills"].mean()) if games else 0.0
    avg_d = float(g["deaths"].mean()) if games else 0.0
    avg_a = float(g["assists"].mean()) if games else 0.0
    kda = round((avg_k + avg_a) / max(avg_d, 0.01), 2)
    mvp = int(g["is_mvp_approx"].sum()) if games else 0
    return {
        "games": games,
        "wins": wins,
        "losses": games - wins,
        "win_rate": round(wins / games * 100, 2) if games else 0.0,
        "avg_kda": kda,
        "avg_score": round(float(g["total_player_score"].mean()), 2) if games else 0.0,
        "mvp_rate": round(mvp / games * 100, 2) if games else 0.0,
    }


def _rating_meta(df: pd.DataFrame) -> dict[str, Any]:
    """对局评分 / MVP 是否可信（依赖入库时 total_player_score > 0）。"""
    n = len(df)
    if n == 0:
        return {
            "rating_games": 0,
            "rating_data_reliable": False,
            "mvp_note": "暂无样本。",
        }
    rated = int((pd.to_numeric(df["total_player_score"], errors="coerce").fillna(0) > 0).sum())
    reliable = rated >= max(3, n // 2)
    mvp_note = (
        "MVP 为「队内评分最高」近似（每场每队至多 1 人，优先 totalScoreRank=1）；"
        "与客户端全场 MVP 徽章可能不一致。"
        if reliable
        else "当前样本中多数对局缺少客户端评分（totalPlayerScore 为 0），"
        "MVP 次数与分路场均评分不可信；请重新同步战绩（SGP 会尝试 DETAILS 补分）。"
    )
    return {
        "rating_games": rated,
        "rating_data_reliable": reliable,
        "mvp_note": mvp_note,
    }


def _pick_best_lane_row(lane_rows: list[dict[str, Any]], min_games: int) -> dict[str, Any] | None:
    """在达到最少场次的分路中选胜率最高者；优先传统五路。"""
    eligible = [r for r in lane_rows if r["games"] >= min_games and r["lane"] in SR_CANONICAL_LANES]
    if not eligible:
        eligible = [r for r in lane_rows if r["games"] >= min_games]
    if not eligible:
        return None
    return max(eligible, key=lambda r: (r["win_rate"], r["games"], r["avg_score"]))


def _lane_block_for_scope(df_scoped: pd.DataFrame, mode_bucket: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """
    个人页「各位置平均评分」：仅召唤师峡谷。
    df_scoped 须为当前玩法筛选后的明细；非峡谷玩法筛选直接返回 None。
    """
    mode_bucket = normalize_mode_arg(mode_bucket)
    if df_scoped.empty:
        return [], "无样本"

    if mode_bucket not in ("all", "sr_like"):
        return None, "分路统计仅适用于召唤师峡谷；大乱斗、斗魂等玩法不提供分路图。"

    if mode_bucket == "all":
        sr = _filter_summoner_rift_df(df_scoped)
    else:
        sr = df_scoped

    if sr.empty:
        return None, "当前筛选下无召唤师峡谷对局，不提供分路统计"

    lane_grp = sr.groupby("lane_cn")["total_player_score"].mean().sort_values(ascending=False)
    rank = [{"lane": k, "avg_score": round(float(v), 2)} for k, v in lane_grp.items()]
    rank.sort(key=lambda x: _lane_sort_key(x["lane"]))
    note = "分路统计仅含召唤师峡谷场次" if mode_bucket == "all" else None
    return rank, note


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
    JOIN user u ON {_person_scope_join("u")}
    """
    qparams = tuple(tp) + _person_scope_params(user_id)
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

    lane_rank, lane_note = _lane_block_for_scope(df_f, mode_bucket)
    rating_meta = _rating_meta(df_f)
    if lane_rank and not rating_meta["rating_data_reliable"]:
        lane_note = (lane_note + "；评分数据不足，分路场均评分仅供参考。") if lane_note else "评分数据不足，分路场均评分仅供参考。"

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
        **rating_meta,
    }
    return out


def lane_performance_stats(
    db_path: Path,
    *,
    min_games_per_lane: int = 3,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """
    队内各玩家在召唤师峡谷各分路的表现（胜率/KDA/评分等），用于「谁打哪路强」。
    仅统计 sr_like；不按其它玩法分桶。
    """
    min_games_per_lane = max(1, int(min_games_per_lane))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT u.id AS user_id, u.display_name,
           d.lane_cn, d.kills, d.deaths, d.assists, d.win,
           d.total_player_score, d.is_mvp_approx,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=tuple(tp) if tp else None)
    note = (
        "仅统计召唤师峡谷（传统五路）。分路来自对局 API 的 individualPosition/teamPosition；"
        f"判定「擅长分路」需该分路至少 {min_games_per_lane} 场。"
    )
    if df.empty:
        return {
            "min_games_per_lane": min_games_per_lane,
            "mode_bucket": "sr_like",
            "mode_label": MODE_BUCKET_LABELS["sr_like"],
            "players": [],
            "lane_leaders": [],
            "note": note,
            "stats_include_ephemeral": include_ephemeral,
            "message": "暂无战绩样本",
        }

    df = _attach_buckets(df)
    sr = _filter_summoner_rift_df(df)
    if sr.empty:
        return {
            "min_games_per_lane": min_games_per_lane,
            "mode_bucket": "sr_like",
            "mode_label": MODE_BUCKET_LABELS["sr_like"],
            "players": [],
            "lane_leaders": [],
            "note": note,
            "stats_include_ephemeral": include_ephemeral,
            "message": "暂无召唤师峡谷对局",
        }

    players_out: list[dict[str, Any]] = []
    for (uid, name), ug in sr.groupby(["user_id", "display_name"]):
        lane_rows: list[dict[str, Any]] = []
        for lane, lg in ug.groupby(ug["lane_cn"].fillna("未知").astype(str)):
            lane = str(lane).strip() or "未知"
            row = {"lane": lane, **_summarize_lane_games(lg)}
            lane_rows.append(row)
        lane_rows.sort(key=lambda x: _lane_sort_key(x["lane"]))
        best = _pick_best_lane_row(lane_rows, min_games_per_lane)
        players_out.append(
            {
                "user_id": int(uid),
                "display_name": str(name),
                "total_sr_games": int(len(ug)),
                "lanes": lane_rows,
                "best_lane": best["lane"] if best else None,
                "best_lane_win_rate": best["win_rate"] if best else None,
                "best_lane_games": best["games"] if best else None,
                "best_lane_avg_kda": best["avg_kda"] if best else None,
            }
        )
    players_out.sort(key=lambda x: (-(x["best_lane_win_rate"] or -1), x["display_name"]))

    lane_leaders: list[dict[str, Any]] = []
    for lane in SR_CANONICAL_LANES:
        best_p: dict[str, Any] | None = None
        for p in players_out:
            for row in p["lanes"]:
                if row["lane"] != lane or row["games"] < min_games_per_lane:
                    continue
                if best_p is None or row["win_rate"] > best_p["win_rate"] or (
                    row["win_rate"] == best_p["win_rate"] and row["games"] > best_p["games"]
                ):
                    best_p = {
                        "lane": lane,
                        "user_id": p["user_id"],
                        "display_name": p["display_name"],
                        "games": row["games"],
                        "win_rate": row["win_rate"],
                        "avg_kda": row["avg_kda"],
                    }
        if best_p:
            lane_leaders.append(best_p)

    rating_meta = _rating_meta(sr)
    return {
        "min_games_per_lane": min_games_per_lane,
        "mode_bucket": "sr_like",
        "mode_label": MODE_BUCKET_LABELS["sr_like"],
        "players": players_out,
        "lane_leaders": lane_leaders,
        "note": note,
        "stats_include_ephemeral": include_ephemeral,
        **rating_meta,
    }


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


def _five_number_summary(s: pd.Series) -> list[float]:
    """Tukey 箱线图五数：须须端为落在围栏内的最值。"""
    s = pd.to_numeric(s, errors="coerce").dropna()
    if len(s) == 0:
        return [0.0, 0.0, 0.0, 0.0, 0.0]
    q1 = float(s.quantile(0.25))
    med = float(s.quantile(0.5))
    q3 = float(s.quantile(0.75))
    iqr = q3 - q1
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    lo = float(max(s.min(), lo_fence))
    hi = float(min(s.max(), hi_fence))
    return [lo, q1, med, q3, hi]


_RANKING_BOXPLOT_METRICS: tuple[tuple[str, str], ...] = (
    ("total_damage", "单场伤害"),
    ("gold_earned", "单场金钱"),
    ("damage_taken", "单场承伤"),
    ("kills", "单场击杀"),
    ("deaths", "单场死亡"),
    ("assists", "单场助攻"),
    ("kda_game", "单场 KDA"),
)


def rankings_metric_boxplots(
    db_path: Path,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    min_games: int = 3,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """
    队内各绑定玩家「单场」指标分布，供箱线图对比（与排行榜同一玩法筛选与场次口径）。
    仅包含在当前筛选下总场次 >= min_games 的玩家。
    """
    mode_bucket = normalize_mode_arg(mode_bucket)
    min_games = max(1, int(min_games))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT u.id as user_id, u.display_name,
           d.kills, d.deaths, d.assists, d.total_damage, d.gold_earned, d.stats_json,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=tuple(tp) if tp else None)
    if df.empty:
        return {
            "min_games": min_games,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "metrics": [],
        }

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        return {
            "min_games": min_games,
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "metrics": [],
        }

    df = df.copy()
    df["damage_taken"] = df["stats_json"].map(_parse_damage_taken_from_stats_json)
    den = df["deaths"].astype(float).clip(lower=0.01)
    df["kda_game"] = (df["kills"].astype(float) + df["assists"].astype(float)) / den

    grp = df.groupby(["user_id", "display_name"])
    eligible: list[tuple[int, str, pd.DataFrame]] = []
    for (uid, name), g in grp:
        if len(g) < min_games:
            continue
        eligible.append((int(uid), str(name), g))
    eligible.sort(key=lambda x: (x[1].lower(), x[0]))

    metrics_out: list[dict[str, Any]] = []
    for col, label in _RANKING_BOXPLOT_METRICS:
        players: list[dict[str, Any]] = []
        for uid, name, g in eligible:
            vals = pd.to_numeric(g[col], errors="coerce").dropna()
            box = _five_number_summary(vals)
            players.append(
                {
                    "user_id": uid,
                    "display_name": name,
                    "games": int(len(g)),
                    "box": [round(x, 2) for x in box],
                    "values": [round(float(v), 2) for v in vals.tolist()],
                }
            )
        metrics_out.append({"key": col, "label": label, "players": players})

    return {
        "min_games": min_games,
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
        "metrics": metrics_out,
    }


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
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON {_person_scope_join("u")}
    """
    qparams = tuple(tp) + _person_scope_params(user_id)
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
    JOIN user u ON {_person_scope_join("u")}
    ORDER BY b.game_creation ASC
    """
    qparams = tuple(tp) + _person_scope_params(user_id)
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


def personal_activity(
    db_path: Path,
    user_id: int,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
    recent_days: int = 7,
) -> dict[str, Any]:
    """个人主页活动热力图：按自然日汇总全量历史，并给出最近 N 天常用英雄。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    recent_days = max(1, min(int(recent_days), 60))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.champion_id, d.champion_name, d.kills, d.deaths, d.assists,
           d.win, d.total_damage, b.game_creation, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON {_person_scope_join("u")}
    ORDER BY b.game_creation ASC
    """
    qparams = tuple(tp) + _person_scope_params(user_id)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {
            "user_id": user_id,
            "days": [],
            "first_date": None,
            "last_date": None,
            "recent_7_days": {
                "days": recent_days,
                "from_date": None,
                "to_date": None,
                "games": 0,
                "active_days": 0,
                "heroes": [],
            },
            "mode_bucket": mode_bucket,
            "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _scope_df(_attach_buckets(df), mode_bucket)
    if df.empty:
        return {
            "user_id": user_id,
            "days": [],
            "first_date": None,
            "last_date": None,
            "recent_7_days": {
                "days": recent_days,
                "from_date": None,
                "to_date": None,
                "games": 0,
                "active_days": 0,
                "heroes": [],
            },
            "mode_bucket": mode_bucket,
            "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
            "message": "该玩法分类下暂无样本",
        }

    df = df.copy()
    df["game_dt"] = pd.to_datetime(df["game_creation"], unit="ms", utc=True).dt.tz_convert("Asia/Shanghai")
    df["game_date"] = df["game_dt"].dt.strftime("%Y-%m-%d")

    days: list[dict[str, Any]] = []
    for game_date, g in df.groupby("game_date", sort=True):
        games = len(g)
        wins = int(pd.to_numeric(g["win"], errors="coerce").fillna(0).sum())
        days.append(
            {
                "date": str(game_date),
                "games": games,
                "wins": wins,
                "losses": games - wins,
                "kills": int(pd.to_numeric(g["kills"], errors="coerce").fillna(0).sum()),
                "deaths": int(pd.to_numeric(g["deaths"], errors="coerce").fillna(0).sum()),
                "assists": int(pd.to_numeric(g["assists"], errors="coerce").fillna(0).sum()),
                "total_damage": int(pd.to_numeric(g["total_damage"], errors="coerce").fillna(0).sum()),
            }
        )

    latest_day = df["game_dt"].max().normalize()
    recent_from = latest_day - pd.Timedelta(days=recent_days - 1)
    recent = df[df["game_dt"] >= recent_from].copy()

    heroes: list[dict[str, Any]] = []
    if not recent.empty:
        for (cid, cname), g in recent.groupby(["champion_id", "champion_name"], dropna=False):
            games = len(g)
            wins = int(pd.to_numeric(g["win"], errors="coerce").fillna(0).sum())
            heroes.append(
                {
                    "champion_id": int(cid),
                    "champion_name": "" if pd.isna(cname) else str(cname),
                    "games": games,
                    "wins": wins,
                    "win_rate": round(wins / games * 100, 2) if games else 0.0,
                    "avg_total_damage": round(
                        float(pd.to_numeric(g["total_damage"], errors="coerce").fillna(0).mean()), 1
                    ),
                    "last_game_creation": int(pd.to_numeric(g["game_creation"], errors="coerce").max()),
                }
            )
        heroes.sort(key=lambda x: (x["games"], x["win_rate"], x["last_game_creation"]), reverse=True)

    return {
        "user_id": user_id,
        "days": days,
        "first_date": days[0]["date"] if days else None,
        "last_date": days[-1]["date"] if days else None,
        "recent_7_days": {
            "days": recent_days,
            "from_date": recent_from.strftime("%Y-%m-%d"),
            "to_date": latest_day.strftime("%Y-%m-%d"),
            "games": int(len(recent)),
            "active_days": int(recent["game_date"].nunique()) if not recent.empty else 0,
            "heroes": heroes[:5],
        },
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def personal_recent_matches(
    db_path: Path,
    user_id: int,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    limit: int = 40,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """个人主页最近对局轻量摘要：只返回当前玩家行，不返回全局 10 人明细。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    limit = max(1, min(int(limit), 100))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT
      b.id AS battle_internal_id, b.game_id, b.game_creation, b.queue_id, b.game_mode,
      b.map_id, b.game_duration, b.platform_id,
      d.id AS detail_id, d.user_row_id, d.puuid, d.summoner_display,
      d.champion_id, d.champion_name, d.team_id, d.lane_cn,
      d.kills, d.deaths, d.assists, d.gold_earned, d.cs, d.win,
      d.vision_score, d.total_damage, d.total_player_score, d.total_score_rank,
      d.team_kills, d.kill_participation, d.is_mvp_approx
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON {_person_scope_join("u")}
    ORDER BY b.game_creation DESC
    """
    qparams = tuple(tp) + _person_scope_params(user_id)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    df = _scope_df(_attach_buckets(df), mode_bucket)
    if df.empty:
        return {
            "user_id": user_id,
            "items": [],
            "limit": limit,
            "mode_bucket": mode_bucket,
            "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    items: list[dict[str, Any]] = []
    for row in df.head(limit).to_dict(orient="records"):
        battle = {
            "id": _json_int(row.get("battle_internal_id")),
            "game_id": _json_int(row.get("game_id")),
            "game_creation": _json_int(row.get("game_creation")),
            "queue_id": _json_int(row.get("queue_id")),
            "game_mode": _json_str(row.get("game_mode")),
            "map_id": _json_int(row.get("map_id")),
            "game_duration": _json_int(row.get("game_duration")),
            "platform_id": _json_str(row.get("platform_id")),
        }
        focus_participant = {
            "id": _json_int(row.get("detail_id")),
            "user_row_id": _json_int(row.get("user_row_id")),
            "puuid": _json_str(row.get("puuid")),
            "summoner_display": _json_str(row.get("summoner_display")),
            "champion_id": _json_int(row.get("champion_id")),
            "champion_name": _json_str(row.get("champion_name")),
            "team_id": _json_int(row.get("team_id")),
            "lane_cn": _json_str(row.get("lane_cn")),
            "kills": _json_int(row.get("kills")),
            "deaths": _json_int(row.get("deaths")),
            "assists": _json_int(row.get("assists")),
            "gold_earned": _json_int(row.get("gold_earned")),
            "cs": _json_int(row.get("cs")),
            "win": _json_int(row.get("win")),
            "vision_score": _json_int(row.get("vision_score")),
            "total_damage": _json_int(row.get("total_damage")),
            "total_player_score": _json_float(row.get("total_player_score")),
            "total_score_rank": _json_int(row.get("total_score_rank")),
            "team_kills": _json_int(row.get("team_kills")),
            "kill_participation": _json_float(row.get("kill_participation")),
            "is_mvp_approx": _json_int(row.get("is_mvp_approx")),
        }
        items.append({"battle": battle, "focus_participant": focus_participant})

    return {
        "user_id": user_id,
        "items": items,
        "limit": limit,
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def _json_int(value: Any) -> int | None:
    if value is None or pd.isna(value):
        return None
    return int(value)


def _json_float(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _json_str(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value)


def duo_same_team_stats(
    db_path: Path,
    user_id_a: int,
    user_id_b: int,
    mode_bucket: str = "sr_like",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
    champion_id: int | None = None,
    champion_id_a: int | None = None,
    champion_id_b: int | None = None,
    recent_limit: int = 15,
) -> dict[str, Any]:
    """
    两名绑定玩家同队场次/胜率。
    champion_id：两人同队，且**其中至少一人**使用该英雄（如「一起排时有人玩男枪」）。
    champion_id_a：两人同队且**仅统计 A 玩**该英雄的局。
    champion_id_b：两人同队且**仅统计 B 玩**该英雄的局。
    默认 mode 由调用方传入（大乱斗传 aram_like）。
    """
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

    champ_sql = ""
    champ_params: list[Any] = []
    if champion_id is not None:
        cid = int(champion_id)
        champ_sql = " AND (d1.champion_id = ? OR d2.champion_id = ?)"
        champ_params = [cid, cid]
    else:
        if champion_id_a is not None:
            champ_sql += " AND d1.champion_id = ?"
            champ_params.append(int(champion_id_a))
        if champion_id_b is not None:
            champ_sql += " AND d2.champion_id = ?"
            champ_params.append(int(champion_id_b))

    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT b.game_id, b.game_creation, b.map_id, b.queue_id, b.game_mode,
           d1.win,
           d1.champion_id AS champion_id_a, d1.champion_name AS champion_name_a,
           d2.champion_id AS champion_id_b, d2.champion_name AS champion_name_b,
           d1.kills AS kills_a, d1.deaths AS deaths_a, d1.assists AS assists_a,
           d2.kills AS kills_b, d2.deaths AS deaths_b, d2.assists AS assists_b
    FROM battle_detail d1
    JOIN battle_detail d2 ON d1.battle_id = d2.battle_id AND d1.team_id = d2.team_id
    JOIN battle b ON b.id = d1.battle_id{eph}{tfrag}
    WHERE d1.puuid = ? AND d2.puuid = ? AND d1.puuid != d2.puuid{champ_sql}
    """
    qparams: tuple[Any, ...] = tuple(tp) + (pa, pb) + tuple(champ_params) if tp else (pa, pb) + tuple(champ_params)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)

    filter_desc: dict[str, Any] = {}
    if champion_id is not None:
        filter_desc = {
            "type": "either_player_champion",
            "champion_id": int(champion_id),
        }
    elif champion_id_a is not None or champion_id_b is not None:
        filter_desc = {
            "type": "player_a_champion" if champion_id_a is not None else "player_b_champion",
            "champion_id_a": int(champion_id_a) if champion_id_a is not None else None,
            "champion_id_b": int(champion_id_b) if champion_id_b is not None else None,
        }

    empty_base: dict[str, Any] = {
        "ok": True,
        "user_a": user_id_a,
        "user_b": user_id_b,
        "games": 0,
        "wins": 0,
        "losses": 0,
        "win_rate": 0.0,
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
        "champion_filter": filter_desc or None,
        "recent_games": [],
    }

    if df.empty:
        empty_base["message"] = "无满足条件的同队对局"
        return empty_base

    df = _attach_buckets(df)
    df = _scope_df(df, mode_bucket)
    if df.empty:
        empty_base["message"] = "该玩法筛选下无共同场次"
        return empty_base

    g = len(df)
    w = int(df["win"].sum())
    lim = max(0, min(int(recent_limit), 50))
    recent: list[dict[str, Any]] = []
    if lim > 0:
        tail = df.sort_values("game_creation", ascending=False).head(lim)
        cid_filter = int(champion_id) if champion_id is not None else None
        for _, row in tail.iterrows():
            who_played: list[str] = []
            if cid_filter is not None:
                if int(row["champion_id_a"]) == cid_filter:
                    who_played.append("a")
                if int(row["champion_id_b"]) == cid_filter:
                    who_played.append("b")
            recent.append(
                {
                    "game_id": int(row["game_id"]),
                    "game_creation": int(row["game_creation"]),
                    "win": bool(int(row["win"])),
                    "who_played_filter_champion": who_played,
                    "champion_a": {
                        "id": int(row["champion_id_a"]),
                        "name": row.get("champion_name_a"),
                        "kda": f"{int(row['kills_a'])}/{int(row['deaths_a'])}/{int(row['assists_a'])}",
                    },
                    "champion_b": {
                        "id": int(row["champion_id_b"]),
                        "name": row.get("champion_name_b"),
                        "kda": f"{int(row['kills_b'])}/{int(row['deaths_b'])}/{int(row['assists_b'])}",
                    },
                }
            )

    if g > 0 and filter_desc.get("type") == "either_player_champion":
        cid = int(champion_id)
        mask_a = df["champion_id_a"].astype(int) == cid
        mask_b = df["champion_id_b"].astype(int) == cid
        cname = str(df.loc[mask_a, "champion_name_a"].iloc[0]) if mask_a.any() else str(
            df.loc[mask_b, "champion_name_b"].iloc[0]
        )
        filter_desc["champion_name"] = cname
        filter_desc["games_user_a_played"] = int(mask_a.sum())
        filter_desc["games_user_b_played"] = int(mask_b.sum())
    elif g > 0 and filter_desc.get("type") == "player_a_champion":
        filter_desc["champion_name"] = str(df.iloc[0].get("champion_name_a") or "")
    elif g > 0 and filter_desc.get("type") == "player_b_champion":
        filter_desc["champion_name"] = str(df.iloc[0].get("champion_name_b") or "")

    return {
        "ok": True,
        "user_a": user_id_a,
        "user_b": user_id_b,
        "games": g,
        "wins": w,
        "losses": g - w,
        "win_rate": round(w / g * 100, 2) if g else 0.0,
        "mode_bucket": mode_bucket,
        "mode_label": MODE_BUCKET_LABELS.get(mode_bucket, mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
        "champion_filter": filter_desc or None,
        "recent_games": recent,
        "note": "按 battle 内同 team_id 判定同队；champion_id 表示两人同队且至少一人使用该英雄。",
    }
