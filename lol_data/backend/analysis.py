# -*- coding: utf-8 -*-
"""战绩统计分析（只读 SQLite，返回 dict 供 Flask JSON 序列化）。"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd


def _conn(db_path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(db_path)
    return c


def personal_stats(db_path: Path, user_id: int) -> dict[str, Any]:
    """单玩家基础统计 + MVP + 位置评分。"""
    sql = """
    SELECT d.*, b.game_creation, b.queue_id
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=(user_id,))
    if df.empty:
        return {
            "user_id": user_id,
            "games": 0,
            "message": "暂无与该玩家关联的战绩（请先同步且确保绑定正确）",
        }

    games = len(df)
    wins = int(df["win"].sum())
    losses = games - wins
    wr = round(wins / games * 100, 2) if games else 0.0
    avg_k = round(df["kills"].mean(), 2)
    avg_d = round(df["deaths"].mean(), 2)
    avg_a = round(df["assists"].mean(), 2)
    kda = round((avg_k + avg_a) / max(avg_d, 0.01), 2)

    mvp = int(df["is_mvp_approx"].sum())
    mvp_rate = round(mvp / games * 100, 2) if games else 0.0
    loss_df = df[df["win"] == 0]
    loss_mvp = int(((loss_df["is_mvp_approx"] == 1)).sum()) if not loss_df.empty else 0

    lane_grp = df.groupby("lane_cn")["total_player_score"].mean().sort_values(ascending=False)
    lane_rank = [{"lane": k, "avg_score": round(float(v), 2)} for k, v in lane_grp.items()]

    # 趣味：躺赢（胜场且队内评分倒数：参团率低于中位数）
    win_df = df[df["win"] == 1]
    lay_win = 0
    if not win_df.empty:
        median_kp = win_df["kill_participation"].median()
        lay_win = int(((win_df["kill_participation"] < median_kp) & (win_df["is_mvp_approx"] == 0)).sum())

    return {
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
        "fun_lay_wins": lay_win,
        "avg_kill_participation": round(float(df["kill_participation"].mean()) * 100, 2),
        "avg_vision_score": round(float(df["vision_score"].mean()), 2),
    }


def rankings(db_path: Path, kind: str = "winrate", limit: int = 20) -> dict[str, Any]:
    """队内排行：winrate | mvp | kda"""
    sql = """
    SELECT u.id as user_id, u.display_name,
           d.kills, d.deaths, d.assists, d.win, d.is_mvp_approx
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    """
    df = pd.read_sql_query(sql, _conn(db_path))
    if df.empty:
        return {"kind": kind, "rows": []}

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

    return {"kind": kind, "rows": rows[:limit]}


def hero_stats(db_path: Path, user_id: int, min_games: int = 3) -> dict[str, Any]:
    """英雄出场与胜率。"""
    sql = """
    SELECT d.champion_id, d.champion_name, d.win
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    """
    df = pd.read_sql_query(sql, _conn(db_path), params=(user_id,))
    if df.empty:
        return {"user_id": user_id, "heroes": [], "best": None, "worst": None}

    grp = df.groupby(["champion_id", "champion_name"])
    heroes: list[dict[str, Any]] = []
    for (cid, cname), g in grp:
        n = len(g)
        w = int(g["win"].sum())
        heroes.append(
            {
                "champion_id": int(cid),
                "champion_name": cname,
                "games": n,
                "wins": w,
                "win_rate": round(w / n * 100, 2) if n else 0,
            }
        )
    heroes.sort(key=lambda x: x["games"], reverse=True)

    filtered = [h for h in heroes if h["games"] >= min_games]
    best = max(filtered, key=lambda x: (x["win_rate"], x["games"])) if filtered else None
    worst = min(filtered, key=lambda x: (x["win_rate"], -x["games"])) if filtered else None

    return {"user_id": user_id, "heroes": heroes, "best": best, "worst": worst}


def party_stats(db_path: Path, min_games: int = 5) -> dict[str, Any]:
    """
    开黑组合：每场、每支队伍只计一条——「该队本局全部已绑定队友」组成的集合。
    不再枚举子集，避免「马维艺+Pocky+拽爷」与「peacebishop+…」在同一局重复计数。
    """
    conn = _conn(db_path)
    total_battles_in_db = int(
        pd.read_sql_query("SELECT COUNT(*) AS c FROM battle", conn)["c"].iloc[0]
    )
    battles_with_any_bound = int(
        pd.read_sql_query(
            """
            SELECT COUNT(DISTINCT d.battle_id) AS c
            FROM battle_detail d
            JOIN user u ON u.puuid = d.puuid
            """,
            conn,
        )["c"].iloc[0]
    )

    sql = """
    SELECT b.game_id, b.id as battle_id, u.id as bound_user_id, d.team_id, d.win
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id
    JOIN user u ON u.puuid = d.puuid
    """
    df = pd.read_sql_query(sql, conn)
    conn.close()

    if df.empty:
        return {
            "combinations": [],
            "best": None,
            "worst": None,
            "reconciliation": {
                "total_battles_in_db": total_battles_in_db,
                "battles_with_any_bound_player": battles_with_any_bound,
                "distinct_battles_with_party_team_ge2": 0,
                "sum_of_all_combo_games": 0,
                "sum_combo_games_matches_list_sum": True,
                "combinations_total_distinct": 0,
                "combinations_rows_returned": 0,
                "notes": _party_stats_reconciliation_notes(),
            },
        }

    uid_map = pd.read_sql_query("SELECT id, display_name FROM user", _conn(db_path))
    id_to_name = dict(zip(uid_map["id"], uid_map["display_name"]))

    combo_stats: dict[tuple[int, ...], list[int]] = defaultdict(lambda: [0, 0])  # wins, total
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

    return {
        "combinations": shown,
        "best": best,
        "worst": worst,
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
            "notes": _party_stats_reconciliation_notes(),
        },
    }


def _party_stats_reconciliation_notes() -> list[str]:
    return [
        "total_battles_in_db：battle 表总局数（全部入库对局）。",
        "sum_of_all_combo_games：所有开黑组合行的 games 之和，等于「每场·每队伍」绑定玩家≥2 人的切片数；同一局若两边都满足，会计 2。",
        "distinct_battles_with_party_team_ge2：至少有一侧满足≥2 名绑定同队的不同对局数；通常 ≤ total_battles_in_db。",
        "若只把接口返回的前 N 行 games 相加，可能小于 sum_of_all_combo_games（接口最多返回 80 行组合）。",
        "battles_with_any_bound_player：detail 里出现过绑定玩家的不同对局数，与首页 bound_party_battles 口径一致。",
    ]


def overview(db_path: Path) -> dict[str, Any]:
    """首页总览：每场对局仅统计一行（避免多名绑定玩家重复计数）。"""
    sql = """
    SELECT b.game_creation, d.win
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id
    JOIN user u ON u.puuid = d.puuid
    WHERE d.id = (
        SELECT MIN(d2.id) FROM battle_detail d2
        JOIN user u2 ON u2.puuid = d2.puuid
        WHERE d2.battle_id = d.battle_id
    )
    ORDER BY b.game_creation ASC
    """
    df = pd.read_sql_query(sql, _conn(db_path))
    battles = pd.read_sql_query("SELECT COUNT(*) as c FROM battle", _conn(db_path))
    total_battles = int(battles["c"].iloc[0]) if not battles.empty else 0

    if df.empty:
        return {
            "total_battles_in_db": total_battles,
            "bound_player_games": 0,
            "overall_win_rate": 0,
            "winrate_series": [],
        }

    games_cnt = len(df)
    wr = round(float(df["win"].mean()) * 100, 2)

    # 累积胜率曲线（按时间，每场一行）
    df["cum_wr"] = df["win"].expanding().mean() * 100
    series = [
        {"t": row["game_creation"], "win_rate_cumulative": round(float(row["cum_wr"]), 2)}
        for _, row in df.iterrows()
    ]

    return {
        "total_battles_in_db": total_battles,
        "bound_party_battles": games_cnt,
        "overall_win_rate": wr,
        "winrate_series": series[-200:],  # 防止过长
    }


def fun_extremes(db_path: Path, limit: int = 5) -> dict[str, Any]:
    """场均送头最多、参团率最低（绑定玩家）。"""
    sql = """
    SELECT u.display_name, u.id as user_id,
           AVG(d.deaths) as ad, AVG(d.kill_participation) as akp
    FROM battle_detail d
    JOIN user u ON u.puuid = d.puuid
    GROUP BY u.id
    HAVING COUNT(*) >= 3
    """
    df = pd.read_sql_query(sql, _conn(db_path))
    if df.empty:
        return {"most_deaths_avg": [], "lowest_kp": []}

    deaths = df.sort_values("ad", ascending=False).head(limit)
    kp = df.sort_values("akp", ascending=True).head(limit)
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
    }
