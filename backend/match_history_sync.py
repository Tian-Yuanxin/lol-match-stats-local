# -*- coding: utf-8 -*-
"""战绩同步：LCU 分页拉取 + 开黑过滤 + 入库。"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from champions import champion_name, load_or_fetch_champion_map, load_or_fetch_icon_key_map
from config import database_abs_path, load_settings
from db import (
    count_imported_matches_for_puuid,
    ensure_battle_ephemeral_schema,
    get_all_puuids,
    get_conn,
    get_user_sgp_server_id,
    insert_battle_details_batch,
    insert_battle_ignore,
    insert_user,
    list_users,
    promote_battle_persistent,
)
from lcu_client import LcuClient
from sgp_client import SgpClient, summoner_ledges_by_puuids
from sgp_servers import (
    common_base_from_table,
    load_league_servers_table,
    match_history_base_from_table,
    resolve_sgp_server_input,
)

LANE_MAP = {
    "TOP": "上单",
    "JUNGLE": "打野",
    "MIDDLE": "中单",
    "BOTTOM": "射手",
    "UTILITY": "辅助",
    "NONE": "灵活",
    "INVALID": "未知",
}

_SCORE_KEYS = (
    "totalPlayerScore",
    "totalScoreRank",
    "playerScore0",
    "playerScore1",
    "playerScore2",
    "playerScore3",
    "playerScore4",
    "playerScore5",
    "playerScore6",
    "playerScore7",
    "playerScore8",
    "playerScore9",
)


def _participant_win_from_stats(st: dict) -> int:
    """LCU stats.win 可能是 bool 或 'Win'/'Fail' 字符串；统一为 0/1。"""
    raw = st.get("win")
    if raw is True or raw == 1:
        return 1
    if raw is False or raw == 0:
        return 0
    if isinstance(raw, str):
        u = raw.strip().lower()
        if u in ("win", "true", "1", "yes"):
            return 1
        if u in ("fail", "loss", "false", "0", "no"):
            return 0
    return 1 if bool(raw) else 0


def _participant_rating_from_stats(st: dict) -> tuple[float, int | None]:
    """客户端对局评分与队内排名（rank=1 为队内最高）。"""
    score = float(st.get("totalPlayerScore") or 0)
    rank_raw = st.get("totalScoreRank")
    rank: int | None
    try:
        rank = int(rank_raw) if rank_raw not in (None, "", 0) else None
    except (TypeError, ValueError):
        rank = None
    return score, rank


def _game_missing_player_scores(game: dict) -> bool:
    """SUMMARY 简表常缺评分，全部为 0 时需尝试 SGP DETAILS 或 LCU 全量局详情。"""
    for p in game.get("participants") or []:
        st = p.get("stats") if isinstance(p.get("stats"), dict) else {}
        if float(st.get("totalPlayerScore") or 0) > 0:
            return False
    return True


def _merge_sgp_details_scores_into_game(game: dict, details_payload: dict) -> dict:
    """将 SGP DETAILS 中的评分字段合并进 LCU Game 结构的 participants.stats。"""
    root = details_payload
    if isinstance(details_payload.get("json"), dict):
        root = details_payload["json"]
    dparts = root.get("participants") or []
    if not isinstance(dparts, list) or not dparts:
        return game

    by_pid: dict[int, dict] = {}
    for dp in dparts:
        if not isinstance(dp, dict):
            continue
        pid = dp.get("participantId")
        if pid is None:
            continue
        by_pid[int(pid)] = dp

    for p in game.get("participants") or []:
        if not isinstance(p, dict):
            continue
        pid = p.get("participantId")
        if pid is None:
            continue
        src = by_pid.get(int(pid))
        if not src:
            continue
        st = p.setdefault("stats", {})
        src_stats = src.get("stats") if isinstance(src.get("stats"), dict) else {}
        for key in _SCORE_KEYS:
            if key in src and src[key] not in (None, ""):
                st[key] = src[key]
            elif key in src_stats and src_stats[key] not in (None, ""):
                st[key] = src_stats[key]
    return game


def _lane_cn(participant: dict) -> str:
    stats = participant.get("stats") or {}
    pos = stats.get("individualPosition") or stats.get("teamPosition") or ""
    if isinstance(pos, str):
        return LANE_MAP.get(pos.upper(), pos or "未知")
    return "未知"


def _summoner_display(player: dict) -> str:
    gn = (player.get("gameName") or "").strip()
    tag = (player.get("tagLine") or "").strip()
    if gn and tag:
        return f"{gn}#{tag}"
    sn = (player.get("summonerName") or "").strip()
    return sn or gn or "未知"


def _party_team_max(bound: set[str], game: dict[str, Any]) -> int:
    """同队绑定好友最大人数。"""
    identities = {}
    for pi in game.get("participantIdentities") or []:
        pid = pi.get("participantId")
        pl = pi.get("player") or {}
        if pid is not None and pl.get("puuid"):
            identities[pid] = pl["puuid"]

    per_team: dict[int, int] = defaultdict(int)
    for part in game.get("participants") or []:
        pid = part.get("participantId")
        tid = part.get("teamId")
        if pid is None or tid is None:
            continue
        puuid = identities.get(pid)
        if puuid and puuid in bound:
            per_team[int(tid)] += 1
    return max(per_team.values()) if per_team else 0


def _compute_team_mvps(participants: list[dict]) -> set[int]:
    """
    近似「队内最佳」：优先 totalScoreRank==1，否则取 totalPlayerScore 最高。
    若全队评分为 0（常见于 SGP SUMMARY 简表），则不标记 MVP，避免随机指定。
    """
    by_team: dict[int, list[tuple[int, float, int | None]]] = defaultdict(list)
    for p in participants:
        pid = p.get("participantId")
        tid = p.get("teamId")
        st = p.get("stats") if isinstance(p.get("stats"), dict) else {}
        if pid is None or tid is None:
            continue
        score, rank = _participant_rating_from_stats(st)
        by_team[int(tid)].append((int(pid), score, rank))

    mvp_ids: set[int] = set()
    for _team_id, arr in by_team.items():
        if not arr:
            continue
        if not any(s > 0 for _, s, _ in arr):
            continue
        by_rank = [x for x in arr if x[2] == 1]
        if len(by_rank) == 1:
            mvp_ids.add(by_rank[0][0])
            continue
        best_pid = max(arr, key=lambda x: (x[1], -(x[2] or 99)))[0]
        mvp_ids.add(best_pid)
    return mvp_ids


def game_to_detail_rows(
    game: dict[str, Any],
    battle_db_id: int,
    puuid_to_user_id: dict[str, int],
    champ_map: dict[int, str],
) -> list[dict[str, Any]]:
    identities = {}
    for pi in game.get("participantIdentities") or []:
        pid = pi.get("participantId")
        pl = pi.get("player") or {}
        if pid is not None:
            identities[int(pid)] = pl

    participants = game.get("participants") or []
    team_kills: dict[int, int] = defaultdict(int)
    for p in participants:
        tid = p.get("teamId")
        st = p.get("stats") or {}
        if tid is not None:
            team_kills[int(tid)] += int(st.get("kills") or 0)

    mvp_ids = _compute_team_mvps(participants)

    rows: list[dict[str, Any]] = []
    for p in participants:
        pid = p.get("participantId")
        tid = p.get("teamId")
        if pid is None or tid is None:
            continue
        pid = int(pid)
        tid = int(tid)
        pl = identities.get(pid) or {}
        puuid = pl.get("puuid") or ""
        st = p.get("stats") or {}
        # 与客户端一致：法术 ID 在 participant 上，一并写入 stats_json 供前端展示
        merged_stats = dict(st)
        if p.get("spell1Id") is not None:
            merged_stats["spell1Id"] = int(p.get("spell1Id") or 0)
        if p.get("spell2Id") is not None:
            merged_stats["spell2Id"] = int(p.get("spell2Id") or 0)
        kills = int(st.get("kills") or 0)
        assists = int(st.get("assists") or 0)
        tk = max(team_kills.get(tid, 0), 1)
        kp = (kills + assists) / tk
        cid = int(p.get("championId") or 0)
        win = _participant_win_from_stats(st)
        pscore, prank = _participant_rating_from_stats(st)

        rows.append(
            {
                "battle_id": battle_db_id,
                "user_row_id": puuid_to_user_id.get(puuid),
                "puuid": puuid,
                "summoner_display": _summoner_display(pl),
                "champion_id": cid,
                "champion_name": champion_name(cid, champ_map),
                "team_id": tid,
                "lane_cn": _lane_cn(p),
                "kills": kills,
                "deaths": int(st.get("deaths") or 0),
                "assists": assists,
                "gold_earned": int(st.get("goldEarned") or 0),
                "cs": int(st.get("totalMinionsKilled") or 0),
                "win": win,
                "vision_score": int(st.get("visionScore") or 0),
                "total_damage": int(st.get("totalDamageDealtToChampions") or 0),
                "total_player_score": pscore,
                "total_score_rank": prank,
                "team_kills": team_kills.get(tid, 0),
                "kill_participation": round(kp, 4),
                "is_mvp_approx": 1 if pid in mvp_ids else 0,
                "stats_json": json.dumps(merged_stats, ensure_ascii=False, separators=(",", ":"), default=str),
            }
        )
    return rows


def _sgp_summary_game_id(entry: dict[str, Any]) -> int | None:
    """SGP SUMMARY 列表单项中取 gameId（与 LeagueAkari SgpGameSummaryLol.json 一致）。"""
    j = entry.get("json")
    if not isinstance(j, dict):
        return None
    gid = j.get("gameId")
    if gid is None:
        return None
    try:
        return int(gid)
    except (TypeError, ValueError):
        return None


def _sgp_perk_flat_from_participant(p: dict[str, Any]) -> dict[str, Any]:
    """SGP participant.perks → LCU stats 扁平符文字段（与 LeagueAkari data-mapper 一致）。"""
    perks = p.get("perks") if isinstance(p.get("perks"), dict) else {}
    styles = perks.get("styles") or []
    out: dict[str, Any] = {}
    if not isinstance(styles, list):
        return out
    for style in styles:
        if not isinstance(style, dict):
            continue
        desc = str(style.get("description") or "").lower()
        if desc == "primarystyle":
            out["perkPrimaryStyle"] = style.get("style")
        elif desc == "substyle":
            out["perkSubStyle"] = style.get("style")
    perk_index = 0
    for style in styles:
        if not isinstance(style, dict):
            continue
        selections = style.get("selections") or []
        if not isinstance(selections, list):
            continue
        for sel in selections:
            if not isinstance(sel, dict):
                continue
            key = f"perk{perk_index}"
            out[key] = sel.get("perk")
            out[f"{key}Var1"] = sel.get("var1")
            out[f"{key}Var2"] = sel.get("var2")
            out[f"{key}Var3"] = sel.get("var3")
            perk_index += 1
            if perk_index > 5:
                return out
    return out


def _sgp_teams_to_lcu(teams: Any, participants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    first_blood_tid: int | None = None
    for p in participants:
        if p.get("firstBloodKill"):
            try:
                first_blood_tid = int(p.get("teamId"))
            except (TypeError, ValueError):
                first_blood_tid = None
            break
    if not isinstance(teams, list):
        return []
    out: list[dict[str, Any]] = []
    for t in teams:
        if not isinstance(t, dict):
            continue
        objs = t.get("objectives") if isinstance(t.get("objectives"), dict) else {}

        def _obj(name: str) -> dict[str, Any]:
            o = objs.get(name)
            return o if isinstance(o, dict) else {}

        baron = _obj("baron")
        dragon = _obj("dragon")
        inh = _obj("inhibitor")
        tower = _obj("tower")
        herald = _obj("riftHerald")
        horde = _obj("horde")
        tid = t.get("teamId")
        try:
            tid_i = int(tid) if tid is not None else -1
        except (TypeError, ValueError):
            tid_i = -1
        out.append(
            {
                "teamId": tid,
                "bans": t.get("bans") or [],
                "baronKills": int(baron.get("kills") or 0),
                "dragonKills": int(dragon.get("kills") or 0),
                "firstBaron": bool(baron.get("first")),
                "firstBlood": first_blood_tid is not None and tid_i == first_blood_tid,
                "firstDargon": bool(dragon.get("first")),
                "firstInhibitor": bool(inh.get("first")),
                "firstTower": bool(tower.get("first")),
                "hordeKills": int(horde.get("kills") or 0),
                "inhibitorKills": int(inh.get("kills") or 0),
                "riftHeraldKills": int(herald.get("kills") or 0),
                "vilemawKills": 0,
                "dominionVictoryScore": 0,
                "towerKills": int(tower.get("kills") or 0),
                "win": "Win" if t.get("win") else "Fail",
            }
        )
    return out


def _sgp_summary_entry_to_lcu_game(entry: dict[str, Any]) -> dict[str, Any] | None:
    """
    SGP SUMMARY 单项（含 metadata + json）→ LCU match-history Game 形状，
    供 game_to_detail_rows 使用。同源 LeagueAkari mapSgpGameSummaryToLcu0Format。
    """
    j = entry.get("json")
    if not isinstance(j, dict):
        return None
    participants = j.get("participants")
    if not isinstance(participants, list) or len(participants) < 1:
        return None
    teams_raw = j.get("teams")
    rest_keys = {k: v for k, v in j.items() if k not in ("participants", "teams")}
    platform_id = rest_keys.get("platformId") or ""

    participant_identities: list[dict[str, Any]] = []
    p2s: list[dict[str, Any]] = []
    for p in participants:
        if not isinstance(p, dict):
            continue
        pid = p.get("participantId")
        participant_identities.append(
            {
                "participantId": pid,
                "player": {
                    "accountId": 0,
                    "currentAccountId": 0,
                    "currentPlatformId": platform_id,
                    "matchHistoryUri": "",
                    "platformId": platform_id,
                    "profileIcon": p.get("profileIcon"),
                    "puuid": p.get("puuid"),
                    "summonerId": p.get("summonerId"),
                    "summonerName": p.get("summonerName"),
                    "tagLine": p.get("riotIdTagline"),
                    "gameName": p.get("riotIdGameName"),
                },
            }
        )
        perk_flat = _sgp_perk_flat_from_participant(p)
        defaults: dict[str, Any] = {
            "earlySurrenderAccomplice": False,
            "causedEarlySurrender": False,
            "firstInhibitorAssist": False,
            "firstInhibitorKill": False,
            "combatPlayerScore": 0,
            "playerScore0": 0,
            "playerScore1": 0,
            "playerScore2": 0,
            "playerScore3": 0,
            "playerScore4": 0,
            "playerScore5": 0,
            "playerScore6": 0,
            "playerScore7": 0,
            "playerScore8": 0,
            "playerScore9": 0,
            "totalPlayerScore": 0,
            "totalScoreRank": 0,
            "objectivePlayerScore": 0,
            "magicalDamageTaken": p.get("magicDamageTaken"),
            "neutralMinionsKilledEnemyJungle": p.get("totalEnemyJungleMinionsKilled"),
            "neutralMinionsKilledTeamJungle": p.get("totalAllyJungleMinionsKilled"),
            "totalTimeCrowdControlDealt": p.get("totalTimeCCDealt"),
        }
        stats: dict[str, Any] = {**defaults, **perk_flat}
        for k, v in p.items():
            if k in ("perks", "challenges", "missions"):
                continue
            stats[k] = v
        p2s.append(
            {
                "championId": p.get("championId"),
                "highestAchievedSeasonTier": "",
                "participantId": pid,
                "spell1Id": p.get("spell1Id"),
                "spell2Id": p.get("spell2Id"),
                "teamId": p.get("teamId"),
                "stats": stats,
                "timeline": {
                    "creepsPerMinDeltas": {},
                    "csDiffPerMinDeltas": {},
                    "damageTakenDiffPerMinDeltas": {},
                    "damageTakenPerMinDeltas": {},
                    "goldPerMinDeltas": {},
                    "lane": p.get("lane"),
                    "participantId": pid,
                    "role": p.get("role"),
                    "xpDiffPerMinDeltas": {},
                    "xpPerMinDeltas": {},
                },
            }
        )

    teams_lcu = _sgp_teams_to_lcu(teams_raw, [x for x in participants if isinstance(x, dict)])

    gc = int(rest_keys.get("gameCreation") or 0)
    game_creation_date = ""
    if gc > 0:
        try:
            game_creation_date = (
                datetime.fromtimestamp(gc / 1000, tz=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )
        except (OSError, OverflowError, ValueError):
            game_creation_date = ""

    out_game: dict[str, Any] = {
        **rest_keys,
        "gameCreationDate": game_creation_date,
        "participantIdentities": participant_identities,
        "participants": p2s,
        "teams": teams_lcu,
    }
    return out_game


def _resolve_sgp_match_history(
    settings: dict, connection_meta: dict[str, str]
) -> tuple[str, str]:
    """
    使用 config/league-servers.json（与 LeagueAkari 同源）+ 可选 settings.sgp.servers 覆盖。
    区服 ID：默认从 LCU 进程命令行解析（sgp_server_id_from_lcu），否则 default_sgp_server_id。
    """
    sgp_cfg = settings.get("sgp") or {}
    sid = ""
    if sgp_cfg.get("auto_sgp_server_from_lcu", True):
        sid = (connection_meta.get("sgp_server_id_from_lcu") or "").strip().upper()
    if not sid:
        sid = (sgp_cfg.get("default_sgp_server_id") or "").strip().upper()
    if not sid:
        return "", ""
    return _resolve_sgp_match_history_by_server_id(settings, sid)


def _resolve_sgp_match_history_by_server_id(settings: dict, sgp_server_id: str) -> tuple[str, str]:
    """按明确区服 ID 解析 matchHistory；settings.sgp.servers 可覆盖表数据。"""
    sgp_cfg = settings.get("sgp") or {}
    sid = (sgp_server_id or "").strip().upper()
    if not sid:
        return "", ""
    table = load_league_servers_table(settings)
    base = match_history_base_from_table(table, sid)
    # 允许仅用 settings 覆盖 match_history_base 而不在 JSON 里出现该 ID
    if not base:
        ov = (sgp_cfg.get("servers") or {}).get(sid) or (sgp_cfg.get("servers") or {}).get(
            sid.lower()
        )
        if isinstance(ov, dict):
            base = (
                (ov.get("match_history_base") or ov.get("matchHistory") or "").strip().rstrip("/")
            )
    return base, sid


def _manual_sgp_token(sgp_cfg: dict) -> str:
    for key in ("entitlement_token", "league_session_token"):
        val = (sgp_cfg.get(key) or "").strip()
        if val:
            return val
    return ""


def _sgp_entitlement_token(sgp_cfg: dict, lcu: LcuClient) -> str:
    manual = _manual_sgp_token(sgp_cfg)
    if manual:
        return manual
    if not sgp_cfg.get("auto_entitlement_from_lcu", True):
        return ""
    try:
        data = lcu.get_entitlements_token()
        return (data.get("accessToken") or "").strip()
    except Exception:
        return ""


def _new_lcu_client_from_settings(settings: dict) -> LcuClient:
    lcu_cfg = settings.get("lcu") or {}
    return LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )


def _resolve_game_full_for_ingest(
    client: LcuClient | None,
    gid: int,
    errors: list[str],
    *,
    prefetched_full: dict[str, Any] | None,
    ctx: str = "",
) -> dict[str, Any] | None:
    """优先使用 SGP SUMMARY 已带的完整 json；否则 LCU get_game。"""
    if prefetched_full is not None:
        return prefetched_full
    if client is None:
        errors.append(f"game {gid} 无详情数据{ctx}")
        return None
    try:
        return client.get_game(gid)
    except Exception as e:
        errors.append(f"game {gid} 详情失败{ctx}: {e}")
        return None


def _enrich_game_scores(
    full: dict[str, Any],
    gid: int,
    errors: list[str],
    sgp_score_enrich: tuple[SgpClient, str, str] | None,
    *,
    ctx: str = "",
) -> dict[str, Any]:
    if not _game_missing_player_scores(full) or not sgp_score_enrich:
        return full
    sgp_http, mh_base, sid = sgp_score_enrich
    try:
        details = sgp_http.get_game_details(mh_base, sid, gid)
        return _merge_sgp_details_scores_into_game(full, details)
    except Exception as e:
        errors.append(f"game {gid} SGP DETAILS 补评分失败{ctx}: {e}")
        return full


def _ingest_one_game(
    db_path: Path,
    client: LcuClient | None,
    target_puuid: str,
    gid: int,
    bound: set[str],
    puuid_to_uid: dict[str, int],
    cmap: dict[int, str],
    party_only: bool,
    party_min: int,
    errors: list[str],
    *,
    prefetched_full: dict[str, Any] | None = None,
    cache_sync: bool = False,
    sgp_score_enrich: tuple[SgpClient, str, str] | None = None,
) -> tuple[int, int, int, int]:
    """处理单场入库；网络请求在持锁外执行，避免 database is locked。"""
    merge_bid: int | None = None
    with get_conn(db_path) as conn:
        row_battle = conn.execute(
            "SELECT id FROM battle WHERE game_id = ?", (gid,)
        ).fetchone()
        if row_battle:
            bid = int(row_battle[0])
            has_me = conn.execute(
                "SELECT 1 FROM battle_detail WHERE battle_id = ? AND puuid = ?",
                (bid, target_puuid),
            ).fetchone()
            if has_me:
                if not cache_sync:
                    promote_battle_persistent(conn, gid)
                return (0, 0, 0, 1)
            merge_bid = bid

    if merge_bid is not None:
        full = _resolve_game_full_for_ingest(
            client, gid, errors, prefetched_full=prefetched_full, ctx="(补缺)"
        )
        if not full:
            return (0, 0, 0, 0)
        full = _enrich_game_scores(full, gid, errors, sgp_score_enrich, ctx="(补缺)")
        with get_conn(db_path) as conn:
            rows = game_to_detail_rows(full, merge_bid, puuid_to_uid, cmap)
            insert_battle_details_batch(conn, rows)
            if not cache_sync:
                promote_battle_persistent(conn, gid)
        return (0, 1, 0, 0)

    full = _resolve_game_full_for_ingest(client, gid, errors, prefetched_full=prefetched_full)
    if not full:
        return (0, 0, 0, 0)
    full = _enrich_game_scores(full, gid, errors, sgp_score_enrich)

    if party_only and _party_team_max(bound, full) < party_min:
        return (0, 0, 1, 0)

    battle_row = {
        "game_id": int(full.get("gameId") or gid),
        "game_creation": int(full.get("gameCreation") or 0),
        "queue_id": full.get("queueId"),
        "game_mode": full.get("gameMode"),
        "map_id": full.get("mapId"),
        "game_duration": full.get("gameDuration"),
        "platform_id": full.get("platformId"),
        "ephemeral": 1 if cache_sync else 0,
    }
    with get_conn(db_path) as conn:
        bid = insert_battle_ignore(conn, battle_row)
        if bid is None:
            return (0, 0, 0, 0)
        rows = game_to_detail_rows(full, bid, puuid_to_uid, cmap)
        insert_battle_details_batch(conn, rows)
        if not cache_sync:
            promote_battle_persistent(conn, gid)
    return (1, 0, 0, 0)


def _game_has_player_detail(
    conn,
    game_id: int,
    puuid: str,
    *,
    persistent_only: bool = False,
) -> bool:
    row = conn.execute(
        """
        SELECT COALESCE(b.ephemeral, 0) AS ephemeral
        FROM battle b
        INNER JOIN battle_detail d ON d.battle_id = b.id
        WHERE b.game_id = ? AND d.puuid = ?
        LIMIT 1
        """,
        (int(game_id), puuid),
    ).fetchone()
    if not row:
        return False
    if persistent_only and int(row["ephemeral"] or 0) == 1:
        return False
    return True


def _page_all_already_imported(
    conn,
    puuid: str,
    game_ids: list[int],
    *,
    persistent_only: bool = False,
) -> bool:
    if not game_ids:
        return False
    for gid in game_ids:
        if not _game_has_player_detail(conn, gid, puuid, persistent_only=persistent_only):
            return False
    return True


def _resolve_sync_start_offset(
    conn,
    puuid: str,
    *,
    party_only: bool,
    older_only: bool,
    start_index_override: int | None,
    cache_sync: bool,
) -> tuple[int, str | None]:
    if start_index_override is not None:
        return max(0, int(start_index_override)), "manual_start_index"
    if not older_only:
        return 0, None
    if party_only:
        return 0, "party_only_page_skip"
    persistent_only = not cache_sync
    n = count_imported_matches_for_puuid(conn, puuid, persistent_only=persistent_only)
    return n, "imported_match_count"


def _sync_walk_limits(sync_cfg: dict[str, Any], cap: int) -> tuple[int, int]:
    """返回 (max_games 额度, 列表最多走过的场次位置，防止全是已入库时死循环)。"""
    cap_i = max(1, int(cap))
    max_walk = int(sync_cfg.get("max_list_positions_per_sync") or 0)
    if max_walk <= 0:
        max_walk = max(cap_i * 5, 10000)
    return cap_i, max_walk


def _sgp_summary_retries(sgp_cfg: dict[str, Any], sync_cfg: dict[str, Any]) -> int:
    raw = sgp_cfg.get("summary_retries") or sync_cfg.get("sgp_summary_retries") or 3
    return max(1, int(raw))


def _sgp_fetch_summary_page(
    sgp_http: SgpClient,
    mh_base: str,
    sgp_server_id: str,
    puuid: str,
    start_index: int,
    chunk: int,
    errors: list[str],
    *,
    retries: int = 3,
) -> dict[str, Any] | None:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            return sgp_http.get_match_history_summary(
                mh_base, sgp_server_id, puuid, start_index, chunk
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_err = e
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
        except Exception as e:
            last_err = e
            break
    errors.append(f"SGP SUMMARY startIndex={start_index} 失败: {last_err}")
    return None


def _sync_result_hints(
    *,
    older_only: bool,
    imported: int,
    merged: int,
    skipped_already: int,
    list_positions: int,
    errors: list[str],
    cap: int,
    scanned_toward_cap: int,
) -> list[str]:
    hints: list[str] = []
    if skipped_already > 0 and imported == 0 and merged == 0 and not older_only:
        hints.append(
            "近期对局已在库中且未勾选「只补更早对局」，会反复扫近期。"
            "请勾选该选项，或填写 start_index 跳过已导入区间后再同步。"
        )
    if errors and scanned_toward_cap < cap:
        if any("locked" in str(e).lower() for e in errors):
            hints.append(
                "数据库繁忙（database is locked）。请勿同时开多个同步/统计页；"
                "重启后端后重试。全员同步建议分批或只填一名玩家的 Riot ID。"
            )
        else:
            hints.append(
                "同步因请求失败提前结束，未拉满 max_games。"
                "可在 config/settings.json 的 sgp.timeout_seconds 调大（建议 30～60）后重试。"
            )
    if list_positions > 0 and imported == 0 and merged == 0 and not errors and older_only:
        hints.append("已遍历到更早区间，但本批没有新对局可入库（可能已达历史尽头或均为开黑过滤跳过）。")
    return hints


def _empty_sync_failure(
    *,
    target_puuid: str,
    party_only: bool,
    cache_sync: bool,
    match_history_source: str,
    sync_mode: str,
    error: str,
    resolved_sgp_server_id: str | None = None,
) -> dict[str, Any]:
    res: dict[str, Any] = {
        "ok": False,
        "sync_mode": sync_mode,
        "match_history_source": match_history_source,
        "target_puuid": target_puuid,
        "party_only": party_only,
        "cache_sync": cache_sync,
        "error": error,
        "imported_battles": 0,
        "merged_detail_into_existing_battle": 0,
        "scanned_games": 0,
        "skipped_not_party": 0,
        "skipped_already_have_detail": 0,
        "skipped_or_duplicate": 0,
        "pagination_duplicate_stop": False,
        "unique_match_ids_seen": 0,
        "explain": "",
        "errors": [],
    }
    if resolved_sgp_server_id:
        res["resolved_sgp_server_id"] = resolved_sgp_server_id
    return res


def _sync_user_matches_sgp(
    db_path,
    target_puuid: str,
    *,
    party_only: bool,
    lcu_client: LcuClient | None,
    cmap: dict[int, str],
    sync_cfg: dict[str, Any],
    cap: int,
    party_min: int,
    sgp_cfg: dict[str, Any],
    mh_base: str,
    sgp_server_id: str,
    entitlement: str,
    cache_sync: bool = False,
    start_offset: int = 0,
    older_only: bool = False,
    stop_on_known_page: bool = True,
    start_offset_source: str | None = None,
    sync_mode: str = "lcu",
    token_source: str = "",
) -> dict[str, Any]:
    """SGP SUMMARY 分页；详情优先用 SUMMARY 内嵌 json（LeagueAkari mapSgpGameSummaryToLcu0Format），缺省时 LCU get_game。"""
    chunk = min(max(int(sgp_cfg.get("page_count") or sync_cfg.get("page_size") or 100), 10), 200)
    verify = bool(sgp_cfg.get("verify_ssl", False))
    sgp_timeout = float(
        sgp_cfg.get("timeout_seconds") or sync_cfg.get("sgp_timeout_seconds") or 30
    )
    sgp_http = SgpClient(entitlement, timeout=sgp_timeout, verify_ssl=verify)
    cap, max_list_walk = _sync_walk_limits(sync_cfg, cap)
    summary_retries = _sgp_summary_retries(sgp_cfg, sync_cfg)

    imported = 0
    merged_detail_into_existing = 0
    scanned = 0
    list_positions = 0
    skipped_party = 0
    skipped_already_have_detail = 0
    errors: list[str] = []
    seen_game_ids: set[int] = set()
    pagination_duplicate_stop = False
    skipped_full_pages = 0
    stopped_early_reason: str | None = None
    start_index = max(0, int(start_offset))
    persistent_skip = not cache_sync

    with get_conn(db_path) as conn:
        bound = get_all_puuids(conn)
        users = list_users(conn)
        puuid_to_uid = {u["puuid"]: int(u["id"]) for u in users}

    while scanned < cap and list_positions < max_list_walk:
        mh = _sgp_fetch_summary_page(
            sgp_http,
            mh_base,
            sgp_server_id,
            target_puuid,
            start_index,
            chunk,
            errors,
            retries=summary_retries,
        )
        if mh is None:
            break

        games = (mh or {}).get("games") or []
        if not games:
            break

        page_gids: list[int] = []
        for entry in games:
            gid = _sgp_summary_game_id(entry if isinstance(entry, dict) else {})
            if gid:
                page_gids.append(gid)

        if start_index > start_offset and page_gids and all(gid in seen_game_ids for gid in page_gids):
            pagination_duplicate_stop = True
            errors.append(
                "SGP 分页疑似无效：startIndex 增大后仍只返回已出现的 gameId。"
            )
            break

        stop_sync = False
        page_skip = False
        with get_conn(db_path) as conn:
            if older_only and _page_all_already_imported(
                conn, target_puuid, page_gids, persistent_only=persistent_skip
            ):
                skipped_full_pages += 1
                page_skip = True

        if page_skip:
            seen_game_ids.update(page_gids)
            if len(games) < chunk:
                break
            start_index += len(games)
            continue

        page_had_games = False
        page_all_known_after = True
        for entry in games:
            if not isinstance(entry, dict):
                continue
            gid = _sgp_summary_game_id(entry)
            if not gid:
                continue
            page_had_games = True
            list_positions += 1
            prefetched = _sgp_summary_entry_to_lcu_game(entry)
            imp, mer, skp, skd = _ingest_one_game(
                db_path,
                lcu_client,
                target_puuid,
                gid,
                bound,
                puuid_to_uid,
                cmap,
                party_only,
                party_min,
                errors,
                prefetched_full=prefetched,
                cache_sync=cache_sync,
                sgp_score_enrich=(sgp_http, mh_base, sgp_server_id),
            )
            imported += imp
            merged_detail_into_existing += mer
            skipped_party += skp
            skipped_already_have_detail += skd
            if skd:
                pass
            else:
                scanned += 1
            if imp or mer or skp or not skd:
                page_all_known_after = False
            if scanned >= cap:
                break

        if (
            older_only
            and stop_on_known_page
            and page_had_games
            and page_all_known_after
        ):
            stopped_early_reason = "all_games_in_page_already_imported"
            stop_sync = True

        seen_game_ids.update(page_gids)
        if stop_sync:
            break
        if scanned >= cap:
            break

        if len(games) < chunk:
            break
        start_index += len(games)

    explain = (
        "战绩列表来自 SGP GET .../player/{puuid}/SUMMARY（startIndex/count）。"
        "max_games 仅统计「非已入库跳过」的场次；已入库的近期局不占额度。"
        "list_positions_walked 为在列表中走过的总位置数。"
        "每场详情优先使用 SUMMARY 条目内嵌 json；缺省回退 LCU get_game。"
    )
    hints = _sync_result_hints(
        older_only=older_only,
        imported=imported,
        merged=merged_detail_into_existing,
        skipped_already=skipped_already_have_detail,
        list_positions=list_positions,
        errors=errors,
        cap=cap,
        scanned_toward_cap=scanned,
    )

    return {
        "ok": len(errors) == 0,
        "sync_incomplete": bool(errors),
        "sync_mode": sync_mode,
        "token_source": token_source,
        "match_history_source": "sgp",
        "resolved_sgp_server_id": sgp_server_id,
        "target_puuid": target_puuid,
        "party_only": party_only,
        "cache_sync": cache_sync,
        "older_only": older_only,
        "start_offset": start_offset,
        "start_offset_source": start_offset_source,
        "stop_on_known_page": stop_on_known_page,
        "stopped_early_reason": stopped_early_reason,
        "skipped_full_pages": skipped_full_pages,
        "max_games_cap": cap,
        "imported_battles": imported,
        "merged_detail_into_existing_battle": merged_detail_into_existing,
        "scanned_games": scanned,
        "list_positions_walked": list_positions,
        "skipped_not_party": skipped_party,
        "skipped_already_have_detail": skipped_already_have_detail,
        "skipped_or_duplicate": skipped_already_have_detail,
        "pagination_duplicate_stop": pagination_duplicate_stop,
        "unique_match_ids_seen": len(seen_game_ids),
        "hints": hints,
        "explain": explain,
        "errors": errors,
    }


def sync_user_matches(
    db_path,
    settings: dict,
    target_puuid: str,
    *,
    max_games: int | None = None,
    party_only: bool = True,
    cache_sync: bool = False,
    older_only: bool = False,
    start_index: int | None = None,
    stop_on_known_page: bool | None = None,
    sync_mode: str = "lcu",
) -> dict[str, Any]:
    """
    同步指定 puuid 的战绩。
    若 settings.sgp.enabled 且配置了有效的 match_history_base，则走 SGP SUMMARY 分页，
    详情优先使用 SUMMARY 内嵌 json（跨区可入库）；缺省时再请求 LCU get_game。否则走 LCU matches 分页。
    party_only=True：仅入库「绑定好友同队人数 ≥ 阈值」的开黑局。
    party_only=False：入库该账号出现在战绩列表中的全部对局。
    cache_sync=True：本会话内新入库的对局均为 ephemeral（不参与统计，退出后端清理）。
    older_only=True：跳过已入库的近期页（整页已有本人明细时不请求详情）；非开黑模式会用已入库局数作为 startIndex/begIndex 起点。
    sync_mode="puuid"：不连接 LCU，仅使用已绑定 puuid + SGP 区服 + settings 中的手动 token。
    """
    sync_cfg = settings.get("sync") or {}
    sync_mode_norm = (sync_mode or "lcu").strip().lower()
    if sync_mode_norm in {"client", "lcu_client"}:
        sync_mode_norm = "lcu"
    if sync_mode_norm in {"direct", "sgp", "puuid_sgp"}:
        sync_mode_norm = "puuid"
    if sync_mode_norm not in {"lcu", "puuid"}:
        return _empty_sync_failure(
            target_puuid=target_puuid,
            party_only=party_only,
            cache_sync=cache_sync,
            match_history_source="unknown",
            sync_mode=sync_mode_norm,
            error="sync_mode 仅支持 lcu 或 puuid。",
        )

    if stop_on_known_page is None:
        stop_on_known_page = bool(sync_cfg.get("stop_on_known_page", True))
    else:
        stop_on_known_page = bool(stop_on_known_page)

    with get_conn(db_path) as conn:
        start_offset, start_offset_source = _resolve_sync_start_offset(
            conn,
            target_puuid,
            party_only=party_only,
            older_only=older_only,
            start_index_override=start_index,
            cache_sync=cache_sync,
        )
    page_size = int(sync_cfg.get("page_size") or 20)
    party_min = int(sync_cfg.get("party_min_bound_players") or 2)
    cap = max_games if max_games is not None else int(sync_cfg.get("max_games_per_sync") or 500)

    sgp_cfg = settings.get("sgp") or {}
    if sync_mode_norm == "puuid" and not sgp_cfg.get("enabled"):
        return _empty_sync_failure(
            target_puuid=target_puuid,
            party_only=party_only,
            cache_sync=cache_sync,
            match_history_source="sgp",
            sync_mode=sync_mode_norm,
            error="PUUID 直连同步需要先启用 settings.sgp.enabled。",
        )

    client: LcuClient | None = None
    if sync_mode_norm == "lcu":
        client = _new_lcu_client_from_settings(settings)

    champ_dir = database_abs_path(settings).parent
    cmap = load_or_fetch_champion_map(champ_dir)
    load_or_fetch_icon_key_map(champ_dir)

    if sgp_cfg.get("enabled"):
        mh_base = ""
        sgp_sid = ""
        with get_conn(db_path) as _conn:
            user_shard = get_user_sgp_server_id(_conn, target_puuid)
        if user_shard:
            mh_base, sgp_sid = _resolve_sgp_match_history_by_server_id(settings, user_shard)
            if not mh_base:
                return {
                    "ok": False,
                    "sync_mode": sync_mode_norm,
                    "match_history_source": "sgp",
                    "target_puuid": target_puuid,
                    "party_only": party_only,
                    "resolved_sgp_server_id": sgp_sid,
                    "error": (
                        f"该玩家在库中配置的区服「{sgp_sid}」在 league-servers.json 中未配置 matchHistory。"
                        "请检查 config/league-servers.json 或 settings.sgp.servers。"
                    ),
                    "imported_battles": 0,
                    "merged_detail_into_existing_battle": 0,
                    "scanned_games": 0,
                    "skipped_not_party": 0,
                    "skipped_already_have_detail": 0,
                    "skipped_or_duplicate": 0,
                    "pagination_duplicate_stop": False,
                    "unique_match_ids_seen": 0,
                    "explain": "",
                    "errors": [],
                }
        elif sync_mode_norm == "puuid":
            mh_base, sgp_sid = _resolve_sgp_match_history_by_server_id(
                settings, sgp_cfg.get("default_sgp_server_id") or ""
            )
        else:
            mh_base, sgp_sid = _resolve_sgp_match_history(settings, client.connection_meta if client else {})
        if not sgp_sid:
            msg = (
                "PUUID 直连同步未解析到区服 ID。请给该玩家绑定 sgp_server_id，"
                "或在 settings.json 设置 sgp.default_sgp_server_id（例如 TENCENT_CQ100）。"
                if sync_mode_norm == "puuid"
                else (
                    "SGP 已启用但未解析到区服 ID。"
                    "请用进程方式连接 LCU（可解析 LeagueClientUx 命令行的 --region / --rso_platform_id），"
                    "或在 settings.json 设置 sgp.default_sgp_server_id（例如 TENCENT_CQ100）。"
                )
            )
            return _empty_sync_failure(
                target_puuid=target_puuid,
                party_only=party_only,
                cache_sync=cache_sync,
                match_history_source="sgp",
                sync_mode=sync_mode_norm,
                error=msg,
            )
        if not mh_base:
            return {
                "ok": False,
                "sync_mode": sync_mode_norm,
                "match_history_source": "sgp",
                "target_puuid": target_puuid,
                "party_only": party_only,
                "resolved_sgp_server_id": sgp_sid,
                "error": (
                    f"区服 {sgp_sid} 在 config/league-servers.json（或 sgp.servers 覆盖）中未找到 matchHistory。"
                    "请检查 league-servers.json 是否为 LeagueAkari 同源文件，或在 settings 中为该区填写 match_history_base。"
                ),
                "imported_battles": 0,
                "merged_detail_into_existing_battle": 0,
                "scanned_games": 0,
                "skipped_not_party": 0,
                "skipped_already_have_detail": 0,
                "skipped_or_duplicate": 0,
                "pagination_duplicate_stop": False,
                "unique_match_ids_seen": 0,
                "explain": "",
                "errors": [],
            }
        token_source = ""
        token = _manual_sgp_token(sgp_cfg)
        if token:
            token_source = "manual"
        elif sync_mode_norm == "puuid" and sgp_cfg.get("auto_entitlement_from_lcu", True):
            try:
                token_client = _new_lcu_client_from_settings(settings)
                token = _sgp_entitlement_token(sgp_cfg, token_client)
                if token:
                    token_source = "lcu"
            except Exception:
                token = ""
        elif sync_mode_norm == "lcu":
            token = _sgp_entitlement_token(sgp_cfg, client)
            if token:
                token_source = "lcu"
        if not token:
            msg = (
                "PUUID 直连同步未获取到 SGP token。请在 settings.json 填写 sgp.entitlement_token "
                "或 sgp.league_session_token；如果允许临时从客户端取 token，请保持客户端已登录并启用 "
                "sgp.auto_entitlement_from_lcu。"
                if sync_mode_norm == "puuid"
                else (
                    "SGP 已启用但未获取到 entitlement token。"
                    "请在 settings.json 填写 sgp.entitlement_token，"
                    "或保持客户端已登录并启用 auto_entitlement_from_lcu（默认 true），"
                    "并确保 LCU /entitlements/v1/token 可访问。"
                )
            )
            return _empty_sync_failure(
                target_puuid=target_puuid,
                party_only=party_only,
                cache_sync=cache_sync,
                match_history_source="sgp",
                sync_mode=sync_mode_norm,
                error=msg,
                resolved_sgp_server_id=sgp_sid,
            )
        return _sync_user_matches_sgp(
            db_path,
            target_puuid,
            party_only=party_only,
            lcu_client=client,
            cmap=cmap,
            sync_cfg=sync_cfg,
            cap=cap,
            party_min=party_min,
            sgp_cfg=sgp_cfg,
            mh_base=mh_base,
            sgp_server_id=sgp_sid,
            entitlement=token,
            cache_sync=cache_sync,
            start_offset=start_offset,
            older_only=older_only,
            stop_on_known_page=stop_on_known_page,
            start_offset_source=start_offset_source,
            sync_mode=sync_mode_norm,
            token_source=token_source,
        )

    imported = 0
    merged_detail_into_existing = 0
    scanned = 0
    list_positions = 0
    skipped_party = 0
    skipped_already_have_detail = 0
    errors: list[str] = []
    seen_game_ids: set[int] = set()
    pagination_duplicate_stop = False
    skipped_full_pages = 0
    stopped_early_reason: str | None = None
    persistent_skip = not cache_sync
    cap, max_list_walk = _sync_walk_limits(sync_cfg, cap)

    beg = max(0, int(start_offset))
    with get_conn(db_path) as conn:
        bound = get_all_puuids(conn)
        users = list_users(conn)
        puuid_to_uid = {u["puuid"]: int(u["id"]) for u in users}

    while scanned < cap and list_positions < max_list_walk:
        end = beg + page_size - 1
        try:
            mh = client.get_match_history_page(target_puuid, beg, end)
        except Exception as e:
            errors.append(f"分页 beg={beg} 失败: {e}")
            break

        games_list = (mh or {}).get("games") or {}
        games = games_list.get("games") or []
        if not games:
            break

        page_gids = [
            int(g.get("gameId") or 0) for g in games if int(g.get("gameId") or 0)
        ]
        # 部分客户端/区服会忽略 begIndex，每页都返回最近一页 → scanned 暴涨但事实上重复
        if beg > start_offset and page_gids and all(gid in seen_game_ids for gid in page_gids):
            pagination_duplicate_stop = True
            errors.append(
                "LCU 分页疑似无效：增大 begIndex 后返回的对局 gameId 仍全部落在已拉取过的范围内，"
                "与「重复扫同一页」一致。可调用 GET /api/lcu/preview-pagination 对比两页验证；"
                "或尝试加大 sync.page_size 单次拉更多；国服可考虑 LeagueAkari 使用的 SGP 线路。"
            )
            break

        stop_sync = False
        page_skip = False
        with get_conn(db_path) as conn:
            if older_only and _page_all_already_imported(
                conn, target_puuid, page_gids, persistent_only=persistent_skip
            ):
                skipped_full_pages += 1
                page_skip = True

        if page_skip:
            seen_game_ids.update(page_gids)
            if len(games) < page_size:
                break
            beg += page_size
            continue

        page_had_games = False
        page_all_known_after = True
        for gwrap in games:
            gid = int(gwrap.get("gameId") or 0)
            if not gid:
                continue
            page_had_games = True
            list_positions += 1
            imp, mer, skp, skd = _ingest_one_game(
                db_path,
                client,
                target_puuid,
                gid,
                bound,
                puuid_to_uid,
                cmap,
                party_only,
                party_min,
                errors,
                prefetched_full=None,
                cache_sync=cache_sync,
            )
            imported += imp
            merged_detail_into_existing += mer
            skipped_party += skp
            skipped_already_have_detail += skd
            if skd:
                pass
            else:
                scanned += 1
            if imp or mer or skp or not skd:
                page_all_known_after = False
            if scanned >= cap:
                break

        if (
            older_only
            and stop_on_known_page
            and page_had_games
            and page_all_known_after
        ):
            stopped_early_reason = "all_games_in_page_already_imported"
            stop_sync = True

        seen_game_ids.update(page_gids)
        if stop_sync:
            break
        if scanned >= cap:
            break

        if len(games) < page_size:
            break
        beg += page_size

    explain = (
        "流程与 LeagueAkari 一致：分页 GET matches (begIndex/endIndex)，再 GET games/{gameId}。"
        "max_games 仅统计非「已入库跳过」场次；list_positions_walked 为列表走过位置数。"
        "skipped_already_have_detail：库中已有该局且已有本人明细。"
    )
    hints = _sync_result_hints(
        older_only=older_only,
        imported=imported,
        merged=merged_detail_into_existing,
        skipped_already=skipped_already_have_detail,
        list_positions=list_positions,
        errors=errors,
        cap=cap,
        scanned_toward_cap=scanned,
    )

    return {
        "ok": len(errors) == 0,
        "sync_incomplete": bool(errors),
        "sync_mode": sync_mode_norm,
        "match_history_source": "lcu",
        "target_puuid": target_puuid,
        "party_only": party_only,
        "cache_sync": cache_sync,
        "older_only": older_only,
        "start_offset": start_offset,
        "start_offset_source": start_offset_source,
        "stop_on_known_page": stop_on_known_page,
        "stopped_early_reason": stopped_early_reason,
        "skipped_full_pages": skipped_full_pages,
        "max_games_cap": cap,
        "imported_battles": imported,
        "merged_detail_into_existing_battle": merged_detail_into_existing,
        "scanned_games": scanned,
        "list_positions_walked": list_positions,
        "skipped_not_party": skipped_party,
        "skipped_already_have_detail": skipped_already_have_detail,
        # 兼容旧前端：数值等同于「已有该局且已有本人明细」
        "skipped_or_duplicate": skipped_already_have_detail,
        "pagination_duplicate_stop": pagination_duplicate_stop,
        "unique_match_ids_seen": len(seen_game_ids),
        "hints": hints,
        "explain": explain,
        "errors": errors,
    }


def import_game_ephemeral(db_path: Path, settings: dict, game_id: int) -> dict[str, Any]:
    """
    按 LCU gameId 拉取单场并入库为会话缓存（battle.ephemeral=1）。
    不参与统计；后端进程正常退出时会删除。若该局已在永久库则拒绝。
    """
    gid = int(game_id)
    lcu_cfg = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )
    champ_dir = database_abs_path(settings).parent
    cmap = load_or_fetch_champion_map(champ_dir)
    load_or_fetch_icon_key_map(champ_dir)

    with get_conn(db_path) as conn:
        ensure_battle_ephemeral_schema(conn)
        ex = conn.execute(
            "SELECT COALESCE(ephemeral, 0) FROM battle WHERE game_id = ?",
            (gid,),
        ).fetchone()
        if ex is not None and int(ex[0]) == 0:
            return {"ok": False, "error": "该局已在永久库中", "game_id": gid}
        if ex is not None and int(ex[0]) == 1:
            conn.execute("DELETE FROM battle WHERE game_id = ?", (gid,))

    try:
        full = client.get_game(gid)
    except Exception as e:
        return {"ok": False, "error": str(e), "game_id": gid}

    with get_conn(db_path) as conn:
        users = list_users(conn)
        puuid_to_uid = {u["puuid"]: int(u["id"]) for u in users}
        battle_row = {
            "game_id": int(full.get("gameId") or gid),
            "game_creation": int(full.get("gameCreation") or 0),
            "queue_id": full.get("queueId"),
            "game_mode": full.get("gameMode"),
            "map_id": full.get("mapId"),
            "game_duration": full.get("gameDuration"),
            "platform_id": full.get("platformId"),
            "ephemeral": 1,
        }
        bid = insert_battle_ignore(conn, battle_row)
        if bid is None:
            return {"ok": False, "error": "写入 battle 失败", "game_id": gid}
        rows = game_to_detail_rows(full, bid, puuid_to_uid, cmap)
        insert_battle_details_batch(conn, rows)

    return {"ok": True, "game_id": gid, "battle_internal_id": bid, "ephemeral": True}


def bind_current_summoner_lcu(
    db_path,
    settings: dict,
    *,
    display_name: str | None = None,
    region: str | None = None,
    favorite_lane: str | None = None,
    sgp_server_id: str | None = None,
) -> dict[str, Any]:
    """本机已登录客户端时，用 current-summoner 写入/更新 user 表（无需拼游戏名）。"""
    lcu_cfg = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )
    try:
        info = client.get_current_summoner()
    except Exception as e:
        return {"ok": False, "error": str(e)}
    puuid = info.get("puuid")
    if not puuid:
        return {"ok": False, "error": "LCU 未返回 puuid，请确认已登录并停留在客户端主界面"}

    gn = (info.get("gameName") or "").strip()
    tl = (info.get("tagLine") or "").strip()
    dn = (display_name or "").strip()
    if not dn:
        dn = f"{gn}#{tl}" if gn and tl else gn or "召唤师"
    summoner_name = (info.get("displayName") or "").strip() or gn or dn
    sid = info.get("summonerId")

    with get_conn(db_path) as conn:
        sid_shard = (sgp_server_id or "").strip().upper() or None
        uid = insert_user(
            conn,
            display_name=dn,
            puuid=puuid,
            game_name=gn or None,
            tag_line=tl or None,
            summoner_name=summoner_name,
            region=region,
            summoner_id=int(sid) if sid is not None else None,
            favorite_lane=favorite_lane,
            sgp_server_id=sid_shard,
        )
        conn.commit()

    return {
        "ok": True,
        "user_id": uid,
        "puuid": puuid,
        "game_name": gn,
        "tag_line": tl,
    }


def bind_summoner_lcu(
    db_path,
    settings: dict,
    *,
    display_name: str,
    summoner_name: str,
    region: str | None = None,
    favorite_lane: str | None = None,
    sgp_server_id: str | None = None,
) -> dict[str, Any]:
    """通过 LCU 查询召唤师并写入 user 表。"""
    lcu_cfg = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )
    try:
        info = client.get_summoner_by_name(summoner_name.strip())
    except Exception as e:
        return {"ok": False, "error": str(e)}

    puuid = info.get("puuid")
    if not puuid:
        return {"ok": False, "error": "未解析到 puuid，请确认昵称与当前客户端大区一致"}

    game_name = info.get("gameName")
    tag_line = info.get("tagLine")
    summoner_id = info.get("summonerId")

    with get_conn(db_path) as conn:
        sid_shard = (sgp_server_id or "").strip().upper() or None
        uid = insert_user(
            conn,
            display_name=display_name.strip() or summoner_name.strip(),
            puuid=puuid,
            game_name=game_name,
            tag_line=tag_line,
            summoner_name=info.get("displayName") or summoner_name.strip(),
            region=region,
            summoner_id=int(summoner_id) if summoner_id is not None else None,
            favorite_lane=favorite_lane,
            sgp_server_id=sid_shard,
        )
        conn.commit()

    return {"ok": True, "user_id": uid, "puuid": puuid}


def _normalize_manual_puuid(raw: str) -> str:
    """允许粘贴无连字符的 32 位 hex，入库格式与 LCU 常见带连字符 UUID 对齐。"""
    s = (raw or "").strip().lower().replace("-", "")
    if len(s) == 32 and all(c in "0123456789abcdef" for c in s):
        return f"{s[0:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:32]}"
    return (raw or "").strip().lower()


def bind_manual_cross_region(
    db_path,
    settings: dict,
    *,
    display_name: str,
    game_name: str,
    tag_line: str,
    puuid: str,
    sgp_server_id: str,
    region: str | None = None,
    favorite_lane: str | None = None,
) -> dict[str, Any]:
    """不经 LCU：手动录入 PUUID + SGP 区服 ID，用于当前客户端不在该区时入库并同步战绩。"""
    sid = (sgp_server_id or "").strip().upper()
    gn = (game_name or "").strip()
    tl = (tag_line or "").strip()
    pid = _normalize_manual_puuid(puuid)
    if not gn or not tl:
        return {"ok": False, "error": "请填写 game_name 与 tag_line（展示用，须与该大区账号一致）"}
    if not pid:
        return {"ok": False, "error": "请填写 PUUID"}
    hex_core = pid.replace("-", "")
    if len(hex_core) < 32 or any(c not in "0123456789abcdef" for c in hex_core):
        return {"ok": False, "error": "PUUID 格式不正确（需为该区服账号下的完整 PUUID）"}

    table = load_league_servers_table(settings)
    if sid not in table:
        return {"ok": False, "error": f"配置中不存在区服「{sid}」，请检查 league-servers.json 或 settings.sgp.servers"}
    if not match_history_base_from_table(table, sid):
        return {"ok": False, "error": f"区服「{sid}」未配置 matchHistory，无法经 SGP 拉取战绩列表"}

    dn = (display_name or "").strip() or f"{gn}#{tl}"
    summoner_name = gn

    with get_conn(db_path) as conn:
        uid = insert_user(
            conn,
            display_name=dn,
            puuid=pid,
            game_name=gn,
            tag_line=tl,
            summoner_name=summoner_name,
            region=region,
            summoner_id=None,
            favorite_lane=favorite_lane,
            sgp_server_id=sid,
        )
        conn.commit()

    return {"ok": True, "user_id": uid, "puuid": pid, "sgp_server_id": sid}


def bind_cross_region_by_riot_id(
    db_path,
    settings: dict,
    *,
    display_name: str,
    game_name: str,
    tag_line: str,
    target_sgp_server_id: str,
    region: str | None = None,
    favorite_lane: str | None = None,
) -> dict[str, Any]:
    """
    跨区 + 昵称：Riot Client player-account 解析全局 PUUID，再用 SGP summoner-ledge 校验目标腾讯大区。
    与 LeagueAkari SearchSummonerModal（跨区分支）同源。
    """
    sid, res_err = resolve_sgp_server_input(settings, target_sgp_server_id)
    if res_err:
        return {"ok": False, "error": res_err}
    if not sid:
        return {"ok": False, "error": "缺少目标区服"}

    sgp_cfg = settings.get("sgp") or {}
    if not sgp_cfg.get("enabled"):
        return {"ok": False, "error": "请先启用 settings.sgp.enabled"}

    table = load_league_servers_table(settings)
    common = common_base_from_table(table, sid)
    if not common:
        return {"ok": False, "error": f"区服「{sid}」未配置 common URL，无法校验召唤师"}
    if not match_history_base_from_table(table, sid):
        return {"ok": False, "error": f"区服「{sid}」未配置 matchHistory，无法同步战绩"}

    gn = (game_name or "").strip()
    tl = (tag_line or "").strip()
    if not gn or not tl:
        return {"ok": False, "error": "请填写 game_name 与 tag_line"}

    lcu_cfg = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )

    try:
        aliases = client.get_player_account_aliases_lookup(gn, tl)
    except Exception as e:
        return {"ok": False, "error": str(e)}

    if not aliases or not isinstance(aliases, list):
        return {"ok": False, "error": "未找到该 Riot ID"}

    first = aliases[0]
    if not isinstance(first, dict):
        return {"ok": False, "error": "Riot 返回格式异常"}

    puuid_raw = (first.get("puuid") or "").strip()
    if not puuid_raw:
        return {"ok": False, "error": "Riot 返回缺少 puuid"}

    pid = _normalize_manual_puuid(puuid_raw)
    alias_obj = first.get("alias") if isinstance(first.get("alias"), dict) else {}
    gn_u = (alias_obj.get("game_name") or gn).strip()
    tl_u = (alias_obj.get("tag_line") or tl).strip()

    tokens: list[str] = []
    try:
        lst = client.get_league_session_token()
        if lst:
            tokens.append(lst)
    except Exception:
        pass
    ent = _sgp_entitlement_token(sgp_cfg, client)
    if ent and ent not in tokens:
        tokens.append(ent)

    if not tokens:
        return {
            "ok": False,
            "error": "无法获取 league-session-token 或 entitlement accessToken，请确认客户端已登录",
        }

    verify = bool(sgp_cfg.get("verify_ssl", False))
    timeout = float(sgp_cfg.get("timeout_seconds") or lcu_cfg.get("timeout_seconds") or 12.5)

    su_list: list[Any] = []
    last_err: str | None = None
    for tok in tokens:
        try:
            su_list = summoner_ledges_by_puuids(
                tok, common, sid, [pid], timeout=timeout, verify_ssl=verify
            )
            if su_list:
                break
        except Exception as e:
            last_err = str(e)

    if not su_list:
        msg = last_err or "SGP 返回空列表"
        return {
            "ok": False,
            "error": (
                f"未能在目标大区「{sid}」校验到召唤师（请确认该 QQ/微信账号在该区已创建角色）。{msg}"
            ),
        }

    summoner = su_list[0] if isinstance(su_list[0], dict) else {}
    summoner_id = summoner.get("id")
    summoner_name = (summoner.get("name") or summoner.get("internalName") or gn_u).strip()

    dn = (display_name or "").strip() or f"{gn_u}#{tl_u}"

    with get_conn(db_path) as conn:
        uid = insert_user(
            conn,
            display_name=dn,
            puuid=pid,
            game_name=gn_u,
            tag_line=tl_u,
            summoner_name=summoner_name or gn_u,
            region=region,
            summoner_id=int(summoner_id) if summoner_id is not None else None,
            favorite_lane=favorite_lane,
            sgp_server_id=sid,
        )
        conn.commit()

    return {
        "ok": True,
        "user_id": uid,
        "puuid": pid,
        "sgp_server_id": sid,
        "game_name": gn_u,
        "tag_line": tl_u,
    }
