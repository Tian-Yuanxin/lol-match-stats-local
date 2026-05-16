# -*- coding: utf-8 -*-
"""开黑趣味统计：仅娱乐口径，依赖 analysis 的玩法分桶与 ephemeral 过滤。"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from analysis import (
    _attach_buckets,
    _battle_ephemeral_join,
    _battle_join_time_sql,
    _battle_time_params,
    _conn,
    _filter_summoner_rift_df,
    _scope_df,
)
from game_modes import MODE_BUCKET_LABELS, normalize_mode_arg


def _party_team_exists_subquery(
    include_ephemeral: bool,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> str:
    eph3 = _battle_ephemeral_join(include_ephemeral, "b3")
    tf3 = _battle_join_time_sql(game_creation_from, game_creation_to, "b3")
    return f"""
    (d.battle_id, d.team_id) IN (
        SELECT d3.battle_id, d3.team_id
        FROM battle_detail d3
        JOIN user u3 ON u3.puuid = d3.puuid
        JOIN battle b3 ON b3.id = d3.battle_id{eph3}{tf3}
        GROUP BY d3.battle_id, d3.team_id
        HAVING COUNT(DISTINCT u3.id) >= 2
    )
    """


def load_party_bound_detail_df(
    db_path: Path,
    mode_bucket: str = "all",
    *,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> tuple[pd.DataFrame, str | None]:
    """已绑定玩家在开黑队（同队绑定≥2）内的明细行；每人每场一行。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sub = _party_team_exists_subquery(
        include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    sql = f"""
    SELECT d.battle_id, d.team_id, d.win,
           d.kills, d.deaths, d.assists,
           d.kill_participation, d.total_damage, d.total_player_score,
           d.lane_cn, d.champion_id, d.stats_json,
           u.id AS bound_user_id, u.display_name, u.game_name, u.tag_line,
           b.game_creation, b.game_duration, b.game_id,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid
    WHERE {sub}
    """
    qparams = tuple(tp + tp) if tp else None
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    filter_note: str | None = None
    notes: list[str] = []
    if game_creation_from is not None or game_creation_to is not None:
        notes.append("已按 game_creation 时间范围筛选（毫秒时间戳，与 LCU 一致）")
    if df.empty:
        return df, "；".join(notes) if notes else filter_note
    df = _attach_buckets(df)
    if mode_bucket != "all":
        df = _scope_df(df, mode_bucket)
        notes.append(f"已按 mode_bucket={mode_bucket} 筛选")
    filter_note = "；".join(notes) if notes else None
    return df, filter_note


def _user_label(row: pd.Series) -> str:
    gn, tl = row.get("game_name"), row.get("tag_line")
    if pd.notna(gn) and str(gn).strip() and pd.notna(tl) and str(tl).strip():
        return f"{str(gn).strip()}#{str(tl).strip()}"
    return str(row.get("display_name") or f"用户{int(row['bound_user_id'])}")


def war_criminal_ranking(
    db_path: Path,
    *,
    min_games: int = 8,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    limit: int = 20,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """战犯榜：开黑局场均死亡高、胜率低、KDA 差综合排序。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    min_games = max(3, int(min_games))
    limit = max(1, min(int(limit), 50))
    legend = (
        "仅统计「同队已绑定玩家≥2」的开黑局。综合分 = 场均死亡×1.2 + (50−胜率)×0.08 − KDA×2（越高越「战犯」）。纯娱乐。"
    )
    if df.empty:
        return {
            "ranking": [],
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    rows: list[dict[str, Any]] = []
    for uid, g in df.groupby("bound_user_id", sort=False):
        n = len(g)
        if n < min_games:
            continue
        w = int(g["win"].sum())
        wr = w / n * 100
        ad = float(g["deaths"].mean())
        ak = float(g["kills"].mean())
        aa = float(g["assists"].mean())
        kda = (ak + aa) / max(ad, 0.01)
        score = ad * 1.2 + (50.0 - wr) * 0.08 - kda * 2.0
        row0 = g.iloc[0]
        rows.append(
            {
                "user_id": int(uid),
                "label": _user_label(row0),
                "party_games": n,
                "wins": w,
                "win_rate": round(wr, 2),
                "avg_deaths": round(ad, 2),
                "avg_kda": round(kda, 2),
                "war_criminal_score": round(score, 2),
            }
        )
    rows.sort(key=lambda x: -x["war_criminal_score"])
    return {
        "ranking": rows[:limit],
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "min_games": min_games,
        "stats_include_ephemeral": include_ephemeral,
    }


def carry_me_ranking(
    db_path: Path,
    *,
    min_wins: int = 5,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    limit: int = 20,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """躺神榜：胜场中参团/伤害偏低但躺赢次数多。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    min_wins = max(3, int(min_wins))
    limit = max(1, min(int(limit), 50))
    legend = (
        "仅开黑胜场：每场若 kill_participation 不高于队内绑定队友的中位数，记一次「疑似躺赢」。"
        "躺神分 = 疑似躺赢场次×2 + 胜场里场均死亡×1.5 − 场均KP×30（越高越躺）。娱乐口径。"
    )
    if df.empty:
        return {
            "ranking": [],
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    carry_scores: list[dict[str, Any]] = []
    for uid, g in df.groupby("bound_user_id", sort=False):
        wins = g[g["win"] == 1]
        nw = len(wins)
        if nw < min_wins:
            continue
        lie_count = 0
        high_death_wins = 0
        for _, row in wins.iterrows():
            bid = int(row["battle_id"])
            team = int(row["team_id"])
            side = df[(df["battle_id"] == bid) & (df["team_id"] == team)]
            if side.empty:
                continue
            kp_med = float(side["kill_participation"].median())
            if float(row["kill_participation"]) <= kp_med + 1e-6:
                lie_count += 1
            if float(row["deaths"]) >= 7:
                high_death_wins += 1
        avg_kp = float(wins["kill_participation"].mean())
        avg_d = float(wins["deaths"].mean())
        score = lie_count * 2.0 + high_death_wins * 1.5 + avg_d * 1.5 - avg_kp * 30.0
        row0 = g.iloc[0]
        carry_scores.append(
            {
                "user_id": int(uid),
                "label": _user_label(row0),
                "party_wins": nw,
                "carry_me_games_est": lie_count,
                "wins_with_deaths_ge_7": high_death_wins,
                "avg_kill_participation_in_wins": round(avg_kp * 100, 2),
                "avg_deaths_in_wins": round(avg_d, 2),
                "carry_god_score": round(score, 2),
            }
        )
    carry_scores.sort(key=lambda x: -x["carry_god_score"])
    return {
        "ranking": carry_scores[:limit],
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "min_wins": min_wins,
        "stats_include_ephemeral": include_ephemeral,
    }


def feed_index_ranking(
    db_path: Path,
    *,
    min_games: int = 8,
    deaths_feed_threshold: int = 8,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    limit: int = 20,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """下饭指数：场均死亡 + 高死亡占比。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    min_games = max(3, int(min_games))
    k = max(3, int(deaths_feed_threshold))
    limit = max(1, min(int(limit), 50))
    legend = f"开黑局内场均死亡与死亡≥{k} 的场次占比（下饭率）。分越高越「厨神」。"
    if df.empty:
        return {
            "ranking": [],
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    rows: list[dict[str, Any]] = []
    for uid, g in df.groupby("bound_user_id", sort=False):
        n = len(g)
        if n < min_games:
            continue
        ad = float(g["deaths"].mean())
        fed = int((g["deaths"] >= k).sum())
        rate = fed / n * 100
        score = ad * 1.5 + rate * 0.35
        row0 = g.iloc[0]
        rows.append(
            {
                "user_id": int(uid),
                "label": _user_label(row0),
                "party_games": n,
                "avg_deaths": round(ad, 2),
                "games_deaths_ge_threshold": fed,
                "feed_rate_pct": round(rate, 2),
                "feed_index": round(score, 2),
            }
        )
    rows.sort(key=lambda x: -x["feed_index"])
    return {
        "ranking": rows[:limit],
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "deaths_feed_threshold": k,
        "min_games": min_games,
        "stats_include_ephemeral": include_ephemeral,
    }


def lane_conflict_stats(
    db_path: Path,
    *,
    mode_bucket: str = "sr_like",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """同队绑定玩家 lane_cn 重复视为抢位置冲突（仅召唤师峡谷）。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    legend = (
        "仅召唤师峡谷：同一对局同队两名以上绑定玩家 lane_cn 相同（含未知位）记冲突；"
        "大乱斗/斗魂等不参与。"
    )
    if mode_bucket not in ("all", "sr_like"):
        return {
            "conflict_games": 0,
            "pair_counts": [],
            "legend": legend,
            "filter_note": "抢位置冲突仅统计召唤师峡谷",
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
            "message": "请将玩法筛选设为「召唤师峡谷」或「全部」（本项只取峡谷局）",
        }

    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    df = _filter_summoner_rift_df(df)
    fn = (fn + "；抢位置仅峡谷") if fn else "抢位置仅峡谷"
    if df.empty:
        return {
            "conflict_games": 0,
            "pair_counts": [],
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    pair_wins: dict[tuple[int, int], list[int]] = defaultdict(list)
    conflict_games = 0
    for (bid, tid), g in df.groupby(["battle_id", "team_id"]):
        win = int(g["win"].iloc[0])
        by_lane: dict[str, list[int]] = defaultdict(list)
        for _, r in g.iterrows():
            lane = str(r["lane_cn"] or "未知").strip() or "未知"
            by_lane[lane].append(int(r["bound_user_id"]))
        hit = False
        for lane, uids in by_lane.items():
            uu = sorted(set(uids))
            if len(uu) < 2:
                continue
            hit = True
            for i in range(len(uu)):
                for j in range(i + 1, len(uu)):
                    a, b = uu[i], uu[j]
                    key = (a, b) if a < b else (b, a)
                    pair_wins[key].append(win)
        if hit:
            conflict_games += 1

    pair_rows: list[dict[str, Any]] = []
    for (ua, ub), seq in pair_wins.items():
        n = len(seq)
        w = sum(seq)
        pair_rows.append(
            {
                "user_a": ua,
                "user_b": ub,
                "conflict_games": n,
                "wins_in_conflict": w,
                "win_rate_pct": round(w / n * 100, 2) if n else 0.0,
            }
        )
    pair_rows.sort(key=lambda x: -x["conflict_games"])
    return {
        "conflict_games": conflict_games,
        "pair_counts": pair_rows[:40],
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def _games_subset_together(df: pd.DataFrame, user_ids: list[int]) -> pd.DataFrame:
    """每行一场：选定用户全体同队且该队为开黑队（df 已是开黑明细子集）。"""
    S = sorted(set(int(x) for x in user_ids if int(x) > 0))
    if len(S) < 1:
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    for (bid, tid), g in df.groupby(["battle_id", "team_id"]):
        uids = set(int(x) for x in g["bound_user_id"].unique())
        if not set(S).issubset(uids):
            continue
        row = g[g["bound_user_id"].isin(S)]
        rows.append(
            {
                "battle_id": int(bid),
                "game_creation": int(g["game_creation"].iloc[0]),
                "win": int(g["win"].iloc[0]),
                "game_duration": int(g["game_duration"].iloc[0] or 0),
                "_party_rows": row,
            }
        )
    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame([{k: v for k, v in r.items() if k != "_party_rows"} for r in rows])
    out["_party_rows"] = [r["_party_rows"] for r in rows]
    return out.sort_values("game_creation").reset_index(drop=True)


def party_streaks_for_users(
    db_path: Path,
    user_ids: list[int],
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """全员同场的开黑子集上的胜负序列与连胜/连败；中断局「祸首」娱乐标。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    legend = "仅统计所选用户全部在同队且该队已满足开黑≥2 绑定；祸首为败局中 deaths 最高者（并列取 user_id 最小）。"
    uids = sorted(set(int(x) for x in user_ids if int(x) > 0))
    if len(uids) < 1:
        return {
            "ok": False,
            "error": "至少选择 1 名用户",
            "legend": legend,
            "stats_include_ephemeral": include_ephemeral,
        }
    if df.empty:
        return {
            "ok": True,
            "user_ids": uids,
            "games_together": 0,
            "current_streak": 0,
            "best_win_streak": 0,
            "worst_loss_streak": 0,
            "last_break": None,
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    sub = _games_subset_together(df, uids)
    if sub.empty:
        return {
            "ok": True,
            "user_ids": uids,
            "games_together": 0,
            "current_streak": 0,
            "best_win_streak": 0,
            "worst_loss_streak": 0,
            "last_break": None,
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    seq = sub["win"].astype(int).tolist()
    n = len(seq)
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

    last_break: dict[str, Any] | None = None
    if n >= 2:
        if seq[-1] == 0 and any(v == 1 for v in seq):
            # 最近一次从连胜断掉：找上一局胜起点
            i = n - 1
            while i >= 0 and seq[i] == 0:
                i -= 1
            if i >= 0:
                party_rows: pd.DataFrame = sub.iloc[n - 1]["_party_rows"]
                sel = party_rows[party_rows["bound_user_id"].isin(uids)]
                if not sel.empty:
                    worst = sel.sort_values(
                        ["deaths", "bound_user_id"], ascending=[False, True]
                    ).iloc[0]
                    last_break = {
                        "battle_id": int(sub.iloc[n - 1]["battle_id"]),
                        "culprit_user_id": int(worst["bound_user_id"]),
                        "culprit_deaths": int(worst["deaths"]),
                        "note": "最近一败（娱乐归咎）",
                    }

    return {
        "ok": True,
        "user_ids": uids,
        "games_together": n,
        "wins": int(sum(seq)),
        "win_rate_pct": round(sum(seq) / n * 100, 2) if n else 0.0,
        "current_streak": current_streak,
        "best_win_streak": best_win,
        "worst_loss_streak": best_loss,
        "last_break": last_break,
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def duo_synergy_extended(
    db_path: Path,
    user_id_a: int,
    user_id_b: int,
    *,
    mode_bucket: str = "sr_like",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """双排扩展：同位置占比、默契分、败局「伪原因」分布。"""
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
    sub_d1 = _party_team_exists_subquery(
        include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    ).replace("(d.battle_id, d.team_id)", "(d1.battle_id, d1.team_id)")
    sql = f"""
    SELECT d1.win, d1.lane_cn AS lane_a, d2.lane_cn AS lane_b,
           d1.deaths AS da, d2.deaths AS db,
           d1.kill_participation AS kpa, d2.kill_participation AS kpb,
           b.game_creation, b.game_duration, b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d1
    JOIN battle_detail d2
      ON d1.battle_id = d2.battle_id AND d1.team_id = d2.team_id
    JOIN battle b ON b.id = d1.battle_id{eph}{tfrag}
    WHERE d1.puuid = ? AND d2.puuid = ?
      AND d1.puuid != d2.puuid
      AND {sub_d1}
    """
    qparams = tuple(tp + tp) + (pa, pb) if tp else (pa, pb)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    if df.empty:
        return {
            "ok": True,
            "user_a": user_id_a,
            "user_b": user_id_b,
            "games": 0,
            "synergy_score": None,
            "same_lane_ratio_pct": None,
            "loss_proxy": {},
            "legend": "扩展双排默契；败局原因为人为标签（时长 proxy），非官方。",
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
            "synergy_score": None,
            "same_lane_ratio_pct": None,
            "loss_proxy": {},
            "message": "该玩法筛选下无样本",
            "mode_bucket": mode_bucket,
            "stats_include_ephemeral": include_ephemeral,
        }

    gcnt = len(df)
    wins = int(df["win"].sum())
    wr = wins / gcnt * 100 if gcnt else 0.0
    shrink = gcnt / (gcnt + 20)
    synergy_score = round((wr - 50) * shrink + 50, 2)

    sr = _filter_summoner_rift_df(df)
    if sr.empty:
        same_lane = 0
        same_lane_ratio = None
    else:
        la = sr["lane_a"].fillna("未知").astype(str).str.strip().replace("", "未知")
        lb = sr["lane_b"].fillna("未知").astype(str).str.strip().replace("", "未知")
        same_lane = int((la == lb).sum())
        same_lane_ratio = round(same_lane / len(sr) * 100, 2) if len(sr) else 0.0

    losses = df[df["win"] == 0]
    loss_proxy: dict[str, Any] = {"fast_loss": 0, "slow_loss": 0, "note": "fast=<25min slow=>35min"}
    if not losses.empty:
        dur_m = losses["game_duration"].astype(float) / 60.0
        loss_proxy["fast_loss"] = int((dur_m < 25).sum())
        loss_proxy["slow_loss"] = int((dur_m > 35).sum())

    return {
        "ok": True,
        "user_a": user_id_a,
        "user_b": user_id_b,
        "games": gcnt,
        "wins": wins,
        "win_rate_pct": round(wr, 2),
        "synergy_score": synergy_score,
        "same_lane_count": same_lane,
        "same_lane_ratio_pct": same_lane_ratio,
        "loss_proxy": loss_proxy,
        "legend": "默契分 = (胜率−50)×场次置信度+50，仅供娱乐；同 lane 重合仅统计峡谷局。",
        "mode_bucket": mode_bucket,
        "stats_include_ephemeral": include_ephemeral,
    }


def duo_debt_metrics(
    db_path: Path,
    user_id_a: int,
    user_id_b: int,
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """互坑、带飞与粗糙「上分债」。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    legend = (
        "败局且两人死亡均≥队内绑定队友中位数 → 互坑；"
        "胜局且 KP 差≥0.35 → 带飞/被带。debt：被带次数−带飞次数（对 A）。"
    )
    if df.empty:
        return {
            "ok": True,
            "user_a": user_id_a,
            "user_b": user_id_b,
            "mutual_int_games": 0,
            "a_carried_b": 0,
            "b_carried_a": 0,
            "debt_score_for_a": 0,
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    mi = acb = bca = 0
    for (bid, tid), g in df.groupby(["battle_id", "team_id"]):
        uids = set(int(x) for x in g["bound_user_id"])
        if user_id_a not in uids or user_id_b not in uids:
            continue
        ra = g[g["bound_user_id"] == user_id_a]
        rb = g[g["bound_user_id"] == user_id_b]
        if ra.empty or rb.empty:
            continue
        ra, rb = ra.iloc[0], rb.iloc[0]
        win = int(ra["win"])
        side_deaths = g["deaths"].astype(float)
        d_med = float(side_deaths.median())
        kpa, kpb = float(ra["kill_participation"]), float(rb["kill_participation"])
        da, db = float(ra["deaths"]), float(rb["deaths"])
        if win == 0 and da >= d_med and db >= d_med:
            mi += 1
        if win == 1 and kpa - kpb >= 0.35:
            acb += 1
        if win == 1 and kpb - kpa >= 0.35:
            bca += 1

    return {
        "ok": True,
        "user_a": user_id_a,
        "user_b": user_id_b,
        "mutual_int_games": mi,
        "a_carried_b": acb,
        "b_carried_a": bca,
        "debt_score_for_a": bca - acb,
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def squad_game_stats(
    db_path: Path,
    user_ids: list[int],
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """固定名单全员同队场次的战力与连胜（与 streak 共用子集）。"""
    df, fn = load_party_bound_detail_df(
        db_path,
        mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    uids = sorted(set(int(x) for x in user_ids if int(x) > 0))
    legend = "统计全员同在一边且该侧开黑≥2 的对局；胜率与连胜基于该子集时间序。"
    if len(uids) < 2:
        return {
            "ok": False,
            "error": "车队至少 2 人",
            "legend": legend,
            "stats_include_ephemeral": include_ephemeral,
        }
    if df.empty:
        return {
            "ok": True,
            "user_ids": uids,
            "games": 0,
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    sub = _games_subset_together(df, uids)
    if sub.empty:
        return {
            "ok": True,
            "user_ids": uids,
            "games": 0,
            "legend": legend,
            "filter_note": fn,
            "mode_bucket": normalize_mode_arg(mode_bucket),
            "stats_include_ephemeral": include_ephemeral,
        }

    seq = sub["win"].astype(int).tolist()
    n = len(seq)
    wins = sum(seq)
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

    dur = sub["game_duration"].astype(float) / 60.0
    avg_dur = round(float(dur.mean()), 2) if n else 0.0

    return {
        "ok": True,
        "user_ids": uids,
        "games": n,
        "wins": wins,
        "win_rate_pct": round(wins / n * 100, 2) if n else 0.0,
        "best_win_streak": best_win,
        "worst_loss_streak": best_loss,
        "avg_duration_min": avg_dur,
        "power_tier": _rough_tier(wins / n * 100 if n else 0),
        "legend": legend,
        "filter_note": fn,
        "mode_bucket": normalize_mode_arg(mode_bucket),
        "stats_include_ephemeral": include_ephemeral,
    }


def _rough_tier(wr: float) -> str:
    if wr >= 58:
        return "车队大腿级"
    if wr >= 52:
        return "稳健上分"
    if wr >= 48:
        return "娱乐摇摆"
    if wr >= 42:
        return "ICU 常驻"
    return "快乐就好"


def daily_omen(
    db_path: Path,
    user_id: int,
    *,
    include_ephemeral: bool = False,
    recent_n: int = 24,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """按日期哈希的稳定娱乐签 + 最近战绩摘要。"""
    recent_n = max(8, min(int(recent_n), 80))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT d.lane_cn, d.champion_id, d.win, b.game_creation,
           b.map_id, b.queue_id, b.game_mode
    FROM battle_detail d
    JOIN battle b ON b.id = d.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = d.puuid AND u.id = ?
    ORDER BY b.game_creation DESC
    LIMIT ?
    """
    qparams = tuple(tp) + (user_id, recent_n) if tp else (user_id, recent_n)
    df = pd.read_sql_query(sql, _conn(db_path), params=qparams)
    disclaimer = "娱乐向运势签，同一自然日同一玩家结果固定；不构成游戏建议。"

    today = datetime.now(timezone.utc).date().isoformat()
    h = hashlib.sha256(f"{today}:{user_id}:lol-omen".encode()).hexdigest()
    seed = int(h[:8], 16)

    if df.empty:
        lines = ["样本不足，宜先同步战绩。", "忌迷信。", "宜心态平和。"]
        return {
            "ok": True,
            "user_id": user_id,
            "date": today,
            "lines": lines,
            "lane_win_rates_recent": [],
            "disclaimer": disclaimer,
            "stats_include_ephemeral": include_ephemeral,
        }

    df = _attach_buckets(df)
    sr = _filter_summoner_rift_df(df)
    tail = sr.head(recent_n)
    lane_wr: list[dict[str, Any]] = []
    for lane, g in tail.groupby(tail["lane_cn"].fillna("未知")):
        nn = len(g)
        lane_wr.append(
            {
                "lane": str(lane),
                "games": nn,
                "win_rate_pct": round(float(g["win"].mean()) * 100, 1) if nn else 0.0,
            }
        )
    lane_wr.sort(key=lambda x: -x["win_rate_pct"])

    best_lane = lane_wr[0]["lane"] if lane_wr else "未知"
    worst_lane = lane_wr[-1]["lane"] if lane_wr else "未知"
    top_champ = (
        tail.groupby("champion_id").size().sort_values(ascending=False).head(3).index.tolist()
    )

    templates = [
        f"宜：近期手感位置「{best_lane}」",
        f"忌：头铁硬玩「{worst_lane}」若连跪",
        f"本命候选：英雄 ID {top_champ[0]}" if top_champ else "忌：不开客户端空算卦",
        ["大吉", "小吉", "平稳", "需谨慎", "欢乐送"][seed % 5],
    ]
    lines = [templates[0], templates[1], templates[2], f"今日签运：{templates[3]}"]

    return {
        "ok": True,
        "user_id": user_id,
        "date": today,
        "lines": lines,
        "lane_win_rates_recent": lane_wr[:8],
        "disclaimer": disclaimer,
        "stats_include_ephemeral": include_ephemeral,
    }


def multikill_scan(
    db_path: Path,
    *,
    min_multikill: int = 4,
    limit: int = 30,
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> dict[str, Any]:
    """扫描 stats_json 中的 largestMultiKill / penta 等（不入库）。"""
    min_multikill = max(3, min(int(min_multikill), 5))
    limit = max(1, min(int(limit), 100))
    eph = _battle_ephemeral_join(include_ephemeral)
    tfrag = _battle_join_time_sql(game_creation_from, game_creation_to, "b")
    tp = _battle_time_params(game_creation_from, game_creation_to)
    sql = f"""
    SELECT bd.stats_json, u.id AS bound_user_id, u.display_name, u.game_name, u.tag_line,
           bd.champion_id, bd.kills, bd.deaths, b.game_id, b.game_creation
    FROM battle_detail bd
    JOIN battle b ON b.id = bd.battle_id{eph}{tfrag}
    JOIN user u ON u.puuid = bd.puuid
    WHERE bd.stats_json IS NOT NULL AND bd.stats_json != ''
    ORDER BY b.game_creation DESC
    LIMIT 8000
    """

    df = pd.read_sql_query(sql, _conn(db_path), params=tuple(tp) if tp else None)
    out: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        label, mk = _multikill_label(r["stats_json"])
        if mk < min_multikill:
            continue
        out.append(
            {
                "game_id": int(r["game_id"]),
                "game_creation": int(r["game_creation"]),
                "user_id": int(r["bound_user_id"]),
                "label": _user_label(r),
                "champion_id": int(r["champion_id"] or 0),
                "multikill": mk,
                "multikill_label": label,
                "kills": int(r["kills"] or 0),
                "source": "auto_scan",
            }
        )
        if len(out) >= limit:
            break

    return {
        "items": out,
        "min_multikill": min_multikill,
        "legend": "从已存 stats_json 扫描 multikill；与手动 highlight 并列展示即可。",
        "stats_include_ephemeral": include_ephemeral,
    }


def _multikill_label(raw: Any) -> tuple[str, int]:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ("", 0)
    try:
        st = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:
        return ("", 0)
    penta = int(st.get("pentaKills") or st.get("pentakills") or 0)
    quad = int(st.get("quadraKills") or st.get("quadrakills") or 0)
    triple = int(st.get("tripleKills") or st.get("triplekills") or 0)
    lm = int(st.get("largestMultiKill") or st.get("largestMultiKillScore") or 0)
    if penta > 0:
        return ("五杀", 5)
    if quad > 0 or lm >= 4:
        return ("四杀", 4)
    if triple > 0 or lm >= 3:
        return ("三杀", 3)
    return ("", 0)


def comeback_stub() -> dict[str, Any]:
    return {
        "available": False,
        "message": "逆风翻盘 / 大优势被翻需局内经济曲线或时间线，当前库未保存；未来可在同步时写入 battle 扩展字段（P3）。",
    }
