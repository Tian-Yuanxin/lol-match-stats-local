# -*- coding: utf-8 -*-
"""战绩同步：LCU 分页拉取 + 开黑过滤 + 入库。"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from champions import champion_name, load_or_fetch_champion_map, load_or_fetch_icon_key_map
from config import database_abs_path, load_settings
from db import (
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
from sgp_client import SgpClient
from sgp_servers import load_league_servers_table, match_history_base_from_table

LANE_MAP = {
    "TOP": "上单",
    "JUNGLE": "打野",
    "MIDDLE": "中单",
    "BOTTOM": "射手",
    "UTILITY": "辅助",
    "NONE": "灵活",
    "INVALID": "未知",
}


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
    """返回本方队内评分第一名的 participantId（按 total_player_score 降序）。"""
    by_team: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for p in participants:
        pid = p.get("participantId")
        tid = p.get("teamId")
        st = p.get("stats") or {}
        score = float(st.get("totalPlayerScore") or 0)
        if pid is None or tid is None:
            continue
        by_team[int(tid)].append((int(pid), score))

    mvp_ids: set[int] = set()
    for team_id, arr in by_team.items():
        if not arr:
            continue
        best_pid = max(arr, key=lambda x: x[1])[0]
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
        win = 1 if bool(st.get("win")) else 0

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
                "total_player_score": float(st.get("totalPlayerScore") or 0),
                "total_score_rank": int(st.get("totalScoreRank") or 0) or None,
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


def _resolve_sgp_match_history(
    settings: dict, connection_meta: dict[str, str]
) -> tuple[str, str]:
    """
    使用 config/league-servers.json（与 LeagueAkari 同源）+ 可选 settings.sgp.servers 覆盖。
    区服 ID：默认从 LCU 进程命令行解析（sgp_server_id_from_lcu），否则 default_sgp_server_id。
    """
    sgp_cfg = settings.get("sgp") or {}
    table = load_league_servers_table(settings)
    sid = ""
    if sgp_cfg.get("auto_sgp_server_from_lcu", True):
        sid = (connection_meta.get("sgp_server_id_from_lcu") or "").strip().upper()
    if not sid:
        sid = (sgp_cfg.get("default_sgp_server_id") or "").strip().upper()
    if not sid:
        return "", ""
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


def _sgp_entitlement_token(sgp_cfg: dict, lcu: LcuClient) -> str:
    manual = (sgp_cfg.get("entitlement_token") or "").strip()
    if manual:
        return manual
    if not sgp_cfg.get("auto_entitlement_from_lcu", True):
        return ""
    try:
        data = lcu.get_entitlements_token()
        return (data.get("accessToken") or "").strip()
    except Exception:
        return ""


def _ingest_one_game_lcu(
    conn,
    client: LcuClient,
    target_puuid: str,
    gid: int,
    bound: set[str],
    puuid_to_uid: dict[str, int],
    cmap: dict[int, str],
    party_only: bool,
    party_min: int,
    errors: list[str],
    *,
    cache_sync: bool = False,
) -> tuple[int, int, int, int]:
    """处理单场入库。返回 (imported, merged, skipped_party, skipped_dup)，各项为 0 或 1。
    cache_sync=False：永久入库（新局 ephemeral=0，必要时 promote）。
    cache_sync=True：会话缓存（新局 ephemeral=1，绝不 promote；关闭后端会删）。
    """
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
        try:
            full = client.get_game(gid)
        except Exception as e:
            errors.append(f"game {gid} 详情失败(补缺): {e}")
            return (0, 0, 0, 0)
        rows = game_to_detail_rows(full, bid, puuid_to_uid, cmap)
        insert_battle_details_batch(conn, rows)
        if not cache_sync:
            promote_battle_persistent(conn, gid)
        return (0, 1, 0, 0)

    try:
        full = client.get_game(gid)
    except Exception as e:
        errors.append(f"game {gid} 详情失败: {e}")
        return (0, 0, 0, 0)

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
    bid = insert_battle_ignore(conn, battle_row)
    if bid is None:
        return (0, 0, 0, 0)

    rows = game_to_detail_rows(full, bid, puuid_to_uid, cmap)
    insert_battle_details_batch(conn, rows)
    if not cache_sync:
        promote_battle_persistent(conn, gid)
    return (1, 0, 0, 0)


def _sync_user_matches_sgp(
    db_path,
    target_puuid: str,
    *,
    party_only: bool,
    lcu_client: LcuClient,
    cmap: dict[int, str],
    sync_cfg: dict[str, Any],
    cap: int,
    party_min: int,
    sgp_cfg: dict[str, Any],
    mh_base: str,
    sgp_server_id: str,
    entitlement: str,
    cache_sync: bool = False,
) -> dict[str, Any]:
    """LeagueAkari 同源：SGP match-history-query SUMMARY 分页 + LCU get_game 详情。"""
    chunk = min(max(int(sgp_cfg.get("page_count") or sync_cfg.get("page_size") or 100), 10), 200)
    verify = bool(sgp_cfg.get("verify_ssl", False))
    sgp_http = SgpClient(entitlement, verify_ssl=verify)

    imported = 0
    merged_detail_into_existing = 0
    scanned = 0
    skipped_party = 0
    skipped_already_have_detail = 0
    errors: list[str] = []
    seen_game_ids: set[int] = set()
    pagination_duplicate_stop = False
    start_index = 0

    while scanned < cap:
        try:
            mh = sgp_http.get_match_history_summary(
                mh_base, sgp_server_id, target_puuid, start_index, chunk
            )
        except Exception as e:
            errors.append(f"SGP SUMMARY startIndex={start_index} 失败: {e}")
            break

        games = (mh or {}).get("games") or []
        if not games:
            break

        page_gids: list[int] = []
        for entry in games:
            gid = _sgp_summary_game_id(entry if isinstance(entry, dict) else {})
            if gid:
                page_gids.append(gid)

        if start_index > 0 and page_gids and all(gid in seen_game_ids for gid in page_gids):
            pagination_duplicate_stop = True
            errors.append(
                "SGP 分页疑似无效：startIndex 增大后仍只返回已出现的 gameId。"
            )
            break

        with get_conn(db_path) as conn:
            bound = get_all_puuids(conn)
            users = list_users(conn)
            puuid_to_uid = {u["puuid"]: int(u["id"]) for u in users}

            for gid in page_gids:
                scanned += 1
                if scanned > cap:
                    break
                imp, mer, skp, skd = _ingest_one_game_lcu(
                    conn,
                    lcu_client,
                    target_puuid,
                    gid,
                    bound,
                    puuid_to_uid,
                    cmap,
                    party_only,
                    party_min,
                    errors,
                    cache_sync=cache_sync,
                )
                imported += imp
                merged_detail_into_existing += mer
                skipped_party += skp
                skipped_already_have_detail += skd

        seen_game_ids.update(page_gids)

        if len(games) < chunk:
            break
        start_index += len(games)

    explain = (
        "战绩列表来自 SGP GET .../player/{puuid}/SUMMARY（startIndex/count），"
        "每场详情仍由 LCU GET .../games/{gameId} 拉取（与 LeagueAkari 展示逻辑一致）。"
        "请在 settings 中填写正确的 default_sgp_server_id 与 match_history_base（可参考 LeagueAkari league-servers.json）；"
        "entitlement 默认从 LCU GET /entitlements/v1/token 的 accessToken 读取。"
    )

    return {
        "ok": True,
        "match_history_source": "sgp",
        "resolved_sgp_server_id": sgp_server_id,
        "target_puuid": target_puuid,
        "party_only": party_only,
        "cache_sync": cache_sync,
        "imported_battles": imported,
        "merged_detail_into_existing_battle": merged_detail_into_existing,
        "scanned_games": scanned,
        "skipped_not_party": skipped_party,
        "skipped_already_have_detail": skipped_already_have_detail,
        "skipped_or_duplicate": skipped_already_have_detail,
        "pagination_duplicate_stop": pagination_duplicate_stop,
        "unique_match_ids_seen": len(seen_game_ids),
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
) -> dict[str, Any]:
    """
    同步指定 puuid 的战绩。
    若 settings.sgp.enabled 且配置了有效的 match_history_base，则走 SGP SUMMARY 分页（与 LeagueAkari 同源），
    详情仍用 LCU get_game；否则走 LCU matches 分页。
    party_only=True：仅入库「绑定好友同队人数 ≥ 阈值」的开黑局。
    party_only=False：入库该账号出现在战绩列表中的全部对局。
    cache_sync=True：本会话内新入库的对局均为 ephemeral（不参与统计，退出后端清理）。
    """
    sync_cfg = settings.get("sync") or {}
    page_size = int(sync_cfg.get("page_size") or 20)
    party_min = int(sync_cfg.get("party_min_bound_players") or 2)
    cap = max_games if max_games is not None else int(sync_cfg.get("max_games_per_sync") or 500)

    lcu_cfg = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu_cfg.get("lockfile_path") or None,
        timeout=float(lcu_cfg.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu_cfg.get("verify_ssl")),
    )

    champ_dir = database_abs_path(settings).parent
    cmap = load_or_fetch_champion_map(champ_dir)
    load_or_fetch_icon_key_map(champ_dir)

    sgp_cfg = settings.get("sgp") or {}
    if sgp_cfg.get("enabled"):
        mh_base = ""
        sgp_sid = ""
        with get_conn(db_path) as _conn:
            user_shard = get_user_sgp_server_id(_conn, target_puuid)
        if user_shard:
            _table = load_league_servers_table(settings)
            mh_base = match_history_base_from_table(_table, user_shard)
            sgp_sid = user_shard
            if not mh_base:
                return {
                    "ok": False,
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
        else:
            mh_base, sgp_sid = _resolve_sgp_match_history(settings, client.connection_meta)
        if not sgp_sid:
            return {
                "ok": False,
                "match_history_source": "sgp",
                "target_puuid": target_puuid,
                "party_only": party_only,
                "error": (
                    "SGP 已启用但未解析到区服 ID。"
                    "请用进程方式连接 LCU（可解析 LeagueClientUx 命令行的 --region / --rso_platform_id），"
                    "或在 settings.json 设置 sgp.default_sgp_server_id（例如 TENCENT_CQ100）。"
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
        if not mh_base:
            return {
                "ok": False,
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
        token = _sgp_entitlement_token(sgp_cfg, client)
        if not token:
            return {
                "ok": False,
                "match_history_source": "sgp",
                "target_puuid": target_puuid,
                "party_only": party_only,
                "resolved_sgp_server_id": sgp_sid,
                "error": (
                    "SGP 已启用但未获取到 entitlement token。"
                    "请在 settings.json 填写 sgp.entitlement_token，"
                    "或保持客户端已登录并启用 auto_entitlement_from_lcu（默认 true），"
                    "并确保 LCU /entitlements/v1/token 可访问。"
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
        )

    imported = 0
    merged_detail_into_existing = 0
    scanned = 0
    skipped_party = 0
    skipped_already_have_detail = 0
    errors: list[str] = []
    seen_game_ids: set[int] = set()
    pagination_duplicate_stop = False

    beg = 0
    while scanned < cap:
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
        if beg > 0 and page_gids and all(gid in seen_game_ids for gid in page_gids):
            pagination_duplicate_stop = True
            errors.append(
                "LCU 分页疑似无效：增大 begIndex 后返回的对局 gameId 仍全部落在已拉取过的范围内，"
                "与「重复扫同一页」一致。可调用 GET /api/lcu/preview-pagination 对比两页验证；"
                "或尝试加大 sync.page_size 单次拉更多；国服可考虑 LeagueAkari 使用的 SGP 线路。"
            )
            break

        with get_conn(db_path) as conn:
            bound = get_all_puuids(conn)
            users = list_users(conn)
            puuid_to_uid = {u["puuid"]: int(u["id"]) for u in users}

            for gwrap in games:
                scanned += 1
                if scanned > cap:
                    break
                gid = int(gwrap.get("gameId") or 0)
                if not gid:
                    continue
                imp, mer, skp, skd = _ingest_one_game_lcu(
                    conn,
                    client,
                    target_puuid,
                    gid,
                    bound,
                    puuid_to_uid,
                    cmap,
                    party_only,
                    party_min,
                    errors,
                    cache_sync=cache_sync,
                )
                imported += imp
                merged_detail_into_existing += mer
                skipped_party += skp
                skipped_already_have_detail += skd

        seen_game_ids.update(page_gids)

        if len(games) < page_size:
            break
        beg += page_size

    explain = (
        "流程与 LeagueAkari 一致：分页 GET /lol-match-history/v1/products/lol/{puuid}/matches "
        "(begIndex/endIndex)，再用返回的 gameId 调用 GET .../games/{gameId}。"
        "skipped_already_have_detail：battle 已在库且 battle_detail 已有当前召唤师（含其它账号先同步过的同一场对局）。"
        "若多名绑定玩家经常组排，后同步的账号会遇到很高的跳过比例，这是预期行为。"
        "merged_detail_into_existing_battle：库中已有该局但此前缺少你的明细行，本次已补齐。"
        "若 pagination_duplicate_stop 为 true，说明 LCU 未按页返回不同对局，此时 scanned_games 会虚高。"
    )

    return {
        "ok": True,
        "match_history_source": "lcu",
        "target_puuid": target_puuid,
        "party_only": party_only,
        "cache_sync": cache_sync,
        "imported_battles": imported,
        "merged_detail_into_existing_battle": merged_detail_into_existing,
        "scanned_games": scanned,
        "skipped_not_party": skipped_party,
        "skipped_already_have_detail": skipped_already_have_detail,
        # 兼容旧前端：数值等同于「已有该局且已有本人明细」
        "skipped_or_duplicate": skipped_already_have_detail,
        "pagination_duplicate_stop": pagination_duplicate_stop,
        "unique_match_ids_seen": len(seen_game_ids),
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
