# -*- coding: utf-8 -*-
"""Flask REST 入口：战绩绑定、同步、统计分析。"""

from __future__ import annotations

import atexit
import csv
from typing import Any
import io
import json
import logging
import re
from html import escape
from pathlib import Path

import requests

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

import analysis
import fun_analysis
import game_modes
import random_draft
from llm_chat import LlmUpstreamError, llm_status_dict, run_llm_chat_turns
from llm_tools import TOOL_DEFINITIONS, flask_test_client_getter
from qq_bot import qq_bot_conversations, qq_bot_status, start_qq_bot_background
from champions import (
    communitydragon_champion_icon_url,
    ddragon_champion_icon_url,
    load_or_fetch_icon_key_map,
)
from config import database_abs_path, ensure_config_file, load_settings
from db import (
    backfill_battle_detail_user_row_ids,
    count_battles,
    count_ephemeral_battles,
    create_llm_share,
    create_night_report_share,
    create_night_report,
    create_squad,
    delete_ephemeral_battles,
    delete_highlight,
    delete_squad,
    get_battle_by_game_id,
    get_conn,
    get_llm_share,
    get_night_report,
    get_night_report_by_share_token,
    get_user,
    get_user_by_game_tag,
    init_db,
    insert_activity_log,
    insert_highlight,
    insert_night_report_comment,
    list_activity_logs,
    list_battle_details,
    list_highlights,
    list_night_reports,
    list_squads,
    list_users,
    query_battles_page,
    query_battles_rich_page,
    update_user_display_name,
)
from lcu_client import LcuClient, read_lcu_connection_info
from match_history_sync import (
    bind_cross_region_by_riot_id,
    bind_current_summoner_lcu,
    bind_manual_cross_region,
    bind_summoner_lcu,
    import_game_ephemeral,
    sync_user_matches,
)
from sgp_servers import (
    league_servers_json_path,
    load_league_servers_table,
    match_history_base_from_table,
    resolve_sgp_server_input,
)

# Windows 10/11 常占用 5000（无线显示/AirPlay 等），勿使用 5000 以免后端启不起来
DEFAULT_PORT = 5050
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = (PROJECT_ROOT / "frontend" / "dist").resolve()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ensure_config_file()
SETTINGS = load_settings()
DB_PATH = database_abs_path(SETTINGS)
init_db(DB_PATH)
try:
    with get_conn(DB_PATH) as conn:
        _bf = backfill_battle_detail_user_row_ids(conn)
    if _bf:
        logger.info("battle_detail.user_row_id 已按 puuid 回填 %s 行（晚绑定玩家纳入统计）", _bf)
except Exception as e:
    logger.warning("启动时回填 user_row_id 失败: %s", e)


def _cleanup_ephemeral_battles_on_exit() -> None:
    try:
        with get_conn(DB_PATH) as conn:
            n = delete_ephemeral_battles(conn)
        if n:
            logger.info("进程退出：已清理 %s 局会话缓存战绩（ephemeral）", n)
    except Exception as e:
        logger.warning("进程退出：清理会话缓存战绩失败: %s", e)


atexit.register(_cleanup_ephemeral_battles_on_exit)

app = Flask(__name__)
CORS(app)


def _request_actor(payload: dict[str, Any] | None = None) -> str:
    raw_user_id = (request.headers.get("X-Lol-Stats-User-Id") or "").strip()
    if raw_user_id:
        try:
            user_id = int(raw_user_id)
            if user_id > 0:
                with get_conn(DB_PATH) as conn:
                    user = get_user(conn, user_id)
                name = " ".join(str((user or {}).get("display_name") or "").split()).strip()
                if name:
                    return name[:80]
        except Exception as e:
            logger.warning("resolve actor user id failed: %s", e)

    raw = (
        request.headers.get("X-Lol-Stats-User")
        or request.headers.get("X-User-Name")
        or request.headers.get("X-Actor")
        or ((payload or {}).get("actor") if isinstance(payload, dict) else "")
        or ""
    )
    actor = " ".join(str(raw).split()).strip()
    return actor[:80] or "anonymous"


def _request_ip() -> str:
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
    return forwarded or (request.remote_addr or "")


def _insert_activity_log(
    *,
    action: str,
    status_code: int | None = None,
    target: str | None = None,
    detail: Any = None,
    payload: dict[str, Any] | None = None,
) -> int:
    with get_conn(DB_PATH) as conn:
        return insert_activity_log(
            conn,
            actor=_request_actor(payload),
            action=action,
            target=target,
            status_code=status_code,
            detail=detail,
            ip=_request_ip(),
            user_agent=request.headers.get("User-Agent") or "",
        )


def _try_activity_log(
    *,
    action: str,
    status_code: int | None = None,
    target: str | None = None,
    detail: Any = None,
) -> None:
    try:
        _insert_activity_log(
            action=action,
            status_code=status_code,
            target=target,
            detail=detail,
        )
    except Exception as e:
        logger.warning("activity log failed: %s", e)


@app.after_request
def _auto_log_mutating_api(response):
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.path.startswith("/api/")
        and request.path != "/api/activity/log"
    ):
        _try_activity_log(
            action=f"{request.method} {request.path}",
            target=request.path,
            status_code=response.status_code,
        )
    return response


def _game_creation_bounds_from_request() -> tuple[int | None, int | None]:
    """Query：game_creation_from / game_creation_to 或 time_from / time_to，毫秒（与 battle.game_creation / LCU gameCreation 一致）。"""

    def _parse(*keys: str) -> int | None:
        for k in keys:
            v = request.args.get(k)
            if v is None or str(v).strip() == "":
                continue
            try:
                return int(float(str(v).strip()))
            except (TypeError, ValueError):
                return None
        return None

    lo = _parse("game_creation_from", "time_from")
    hi = _parse("game_creation_to", "time_to")
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return lo, hi


def _time_filter_kwargs() -> dict[str, Any]:
    lo, hi = _game_creation_bounds_from_request()
    return {"game_creation_from": lo, "game_creation_to": hi}


def ok(data=None, **extra):
    body: dict[str, Any] = {"ok": True}
    lo, hi = _game_creation_bounds_from_request()
    tf: dict[str, Any] | None = None
    if lo is not None or hi is not None:
        tf = {"game_creation_from": lo, "game_creation_to": hi}
    if data is not None:
        if isinstance(data, dict) and tf is not None:
            body["data"] = {**data, "time_filter": tf}
        else:
            body["data"] = data
            if tf is not None and not isinstance(data, dict):
                body["time_filter"] = tf
    elif tf is not None:
        body["time_filter"] = tf
    body.update(extra)
    return jsonify(body)


def _parse_riot_id(s: str) -> tuple[str, str] | None:
    """客户端展示的 GameName#TAG；按最后一个 # 拆分（TAG 内通常不含 #）。"""
    s = (s or "").strip()
    if "#" not in s:
        return None
    i = s.rfind("#")
    left, right = s[:i].strip(), s[i + 1 :].strip()
    if left and right:
        return left, right
    return None


def _game_tag_from_query() -> tuple[str, str]:
    """Query: game_name / gameName + tag_line / tagLine，或单独 riot_id / riotId（URL 编码 # 为 %23）。"""
    gn = request.args.get("game_name") or request.args.get("gameName") or ""
    tl = request.args.get("tag_line") or request.args.get("tagLine") or ""
    riot = request.args.get("riot_id") or request.args.get("riotId") or ""
    gn = str(gn).strip()
    tl = str(tl).strip()
    riot = str(riot).strip()
    if riot and (not gn or not tl):
        p = _parse_riot_id(riot)
        if p:
            gn, tl = p
    return gn, tl


def _game_tag_from_payload(payload: dict) -> tuple[str, str]:
    gn = payload.get("game_name") or payload.get("gameName") or ""
    tl = payload.get("tag_line") or payload.get("tagLine") or ""
    riot = payload.get("riot_id") or payload.get("riotId") or ""
    gn = str(gn).strip()
    tl = str(tl).strip()
    riot = str(riot).strip()
    if riot and (not gn or not tl):
        p = _parse_riot_id(riot)
        if p:
            gn, tl = p
    return gn, tl


def _match_sync_kwargs(payload: dict) -> dict[str, Any]:
    """从 POST body / settings 解析战绩同步选项。"""
    sync_cfg = SETTINGS.get("sync") or {}
    party_only = payload.get("party_only")
    if party_only is None:
        party_only = bool(sync_cfg.get("party_only", True))
    else:
        party_only = bool(party_only)
    stop_on_known_page = payload.get("stop_on_known_page")
    if stop_on_known_page is None:
        stop_on_known_page = bool(sync_cfg.get("stop_on_known_page", True))
    else:
        stop_on_known_page = bool(stop_on_known_page)
    start_index = payload.get("start_index")
    sync_mode = str(payload.get("sync_mode") or payload.get("syncMode") or "lcu").strip()
    return {
        "party_only": party_only,
        "older_only": bool(payload.get("older_only", False)),
        "start_index": int(start_index) if start_index is not None else None,
        "stop_on_known_page": stop_on_known_page,
        "sync_mode": sync_mode,
    }


def fail(message: str, code: str = "error", status: int = 400):
    return jsonify({"ok": False, "error": message, "code": code}), status


@app.post("/api/activity/log")
def api_activity_log_create():
    payload = request.get_json(silent=True) or {}
    action = str(payload.get("action") or "").strip()
    if not action:
        return fail("缺少 action", code="validation")
    detail = payload.get("detail")
    if detail is not None and not isinstance(detail, (dict, list, str, int, float, bool)):
        detail = str(detail)
    log_id = _insert_activity_log(
        action=action,
        target=str(payload.get("target") or "").strip() or None,
        status_code=200,
        detail=detail,
        payload=payload,
    )
    return ok({"id": log_id})


@app.get("/api/activity/logs")
def api_activity_logs():
    limit = int(request.args.get("limit") or 100)
    with get_conn(DB_PATH) as conn:
        rows = list_activity_logs(conn, limit=limit)
    return ok({"logs": rows})


def _resolve_sgp_server_or_fail(raw: str | None):
    """用户输入大区（中文名或 TENCENT_*）→ 规范化 ID；空输入返回 (None, None)。"""
    if raw is None or str(raw).strip() == "":
        return None, None
    sid, err = resolve_sgp_server_input(SETTINGS, str(raw).strip())
    return sid, err


def _mode_query_param() -> str:
    return game_modes.normalize_mode_arg(request.args.get("mode"))


def _include_ephemeral_query() -> bool:
    """为 true 时统计包含会话缓存局（ephemeral）；默认仅永久入库。"""
    v = request.args.get("include_ephemeral") or request.args.get("include_cache")
    if v is None:
        return False
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _bool_query_arg(name: str, default: bool) -> bool:
    v = request.args.get(name)
    if v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _bool_payload_arg(payload: dict[str, Any], name: str, default: bool) -> bool:
    if name not in payload:
        return default
    v = payload.get(name)
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _time_filter_kwargs_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    def _parse(*keys: str) -> int | None:
        for k in keys:
            v = payload.get(k)
            if v is None or str(v).strip() == "":
                continue
            try:
                return int(float(str(v).strip()))
            except (TypeError, ValueError):
                return None
        return None

    lo = _parse("game_creation_from", "time_from")
    hi = _parse("game_creation_to", "time_to")
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return {"game_creation_from": lo, "game_creation_to": hi}


def _lcu_info_html_page(payload: dict | None, error: str | None, http_status: int = 200) -> Response:
    """Readable HTML so browsers do not look blank; paths may contain non-ASCII."""
    if error:
        inner = f"<h1>LCU info — error</h1><p style=\"color:#b00\">{escape(error)}</p>"
    else:
        assert payload is not None
        rows = "".join(
            f"<tr><th>{escape(k)}</th><td><code>{escape(str(v))}</code></td></tr>"
            for k, v in sorted(payload.items())
        )
        inner = f"""<h1>LCU info</h1>
<p>LCU is the League Client API on <strong>127.0.0.1</strong> only; port comes from lockfile. Password is never shown.</p>
<table>{rows}</table>"""
    html = f"""<!DOCTYPE html><html lang="en"><head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>LCU info</title>
<style>body{{font-family:system-ui,Segoe UI,sans-serif;margin:24px;background:#f4f4f4;color:#111}}
table{{border-collapse:collapse;background:#fff;max-width:900px}} th,td{{border:1px solid #ccc;padding:10px;text-align:left}}
th{{width:200px;background:#eee}} code{{word-break:break-all}}</style></head><body>
{inner}
<p style="margin-top:20px"><a href="/api/lcu/info">Same data as JSON</a>
 · <a href="/api/lcu/info?format=html">This page</a></p>
</body></html>"""
    return Response(html, status=http_status, mimetype="text/html; charset=utf-8")


@app.errorhandler(Exception)
def handle_err(e):
    from werkzeug.exceptions import HTTPException

    if isinstance(e, HTTPException):
        return jsonify({"ok": False, "error": e.description or str(e), "code": e.code}), e.code
    logger.exception("未处理异常: %s", e)
    return fail(str(e) or "服务器内部错误", code="internal", status=500)


@app.get("/api/ping")
def ping():
    """不访问数据库，用于确认 Flask 已监听。"""
    return ok({"msg": "pong"})


@app.get("/api/health")
def health():
    try:
        with get_conn(DB_PATH) as conn:
            n = count_battles(conn)
            ne = count_ephemeral_battles(conn)
        return ok(
            {
                "database": str(DB_PATH),
                "battles": n,
                "ephemeral_battles": ne,
                "persistent_battles": max(0, n - ne),
            }
        )
    except Exception as e:
        logger.exception("health DB 失败")
        return jsonify({"ok": False, "error": str(e), "database": str(DB_PATH)}), 503


@app.post("/api/users")
def api_create_user():
    """绑定召唤师：lcu | manual_sgp | cross_sgp（跨区 Riot ID + SGP 校验）。"""
    payload = request.get_json(silent=True) or {}
    bind_mode = str(payload.get("bind_mode") or "lcu").strip().lower()
    region = (payload.get("region") or "").strip() or None
    lane = (payload.get("favorite_lane") or "").strip() or None
    sgp_opt = (payload.get("sgp_server_id") or payload.get("sgpServerId") or "").strip() or None

    if bind_mode == "manual_sgp":
        display_name = (payload.get("display_name") or "").strip()
        gn, tl = _game_tag_from_payload(payload)
        if not gn or not tl:
            gn = (payload.get("game_name") or "").strip()
            tl = (payload.get("tag_line") or "").strip()
        puuid = (payload.get("puuid") or "").strip()
        sid_raw = (payload.get("sgp_server_id") or payload.get("sgpServerId") or "").strip()
        if not puuid or not sid_raw:
            return fail("manual_sgp 须提供 puuid 与 sgp_server_id", code="validation")
        resolved_sid, err = _resolve_sgp_server_or_fail(sid_raw)
        if err:
            return fail(err, code="validation")
        if not resolved_sid:
            return fail("无法解析区服", code="validation")
        try:
            res = bind_manual_cross_region(
                DB_PATH,
                SETTINGS,
                display_name=display_name or (f"{gn}#{tl}" if gn and tl else ""),
                game_name=gn,
                tag_line=tl,
                puuid=puuid,
                sgp_server_id=resolved_sid,
                region=region,
                favorite_lane=lane,
            )
        except Exception as e:
            logger.warning("手动绑定失败: %s", e)
            return fail(str(e), code="internal", status=500)
        if not res.get("ok"):
            return fail(res.get("error", "绑定失败"), code="bind")
        return ok(res)

    if bind_mode == "cross_sgp":
        display_name = (payload.get("display_name") or "").strip()
        gn, tl = _game_tag_from_payload(payload)
        if not gn or not tl:
            gn = (payload.get("game_name") or "").strip()
            tl = (payload.get("tag_line") or "").strip()
        target = (payload.get("sgp_server_id") or payload.get("sgpServerId") or "").strip()
        if not gn or not tl or not target:
            return fail("cross_sgp 须提供 game_name、tag_line（或 riot_id）与 sgp_server_id", code="validation")
        try:
            res = bind_cross_region_by_riot_id(
                DB_PATH,
                SETTINGS,
                display_name=display_name,
                game_name=gn,
                tag_line=tl,
                target_sgp_server_id=target,
                region=region,
                favorite_lane=lane,
            )
        except Exception as e:
            logger.warning("跨区昵称绑定失败: %s", e)
            return fail(str(e), code="internal", status=500)
        if not res.get("ok"):
            return fail(res.get("error", "绑定失败"), code="bind")
        return ok(res)

    display_name = (payload.get("display_name") or "").strip()
    summoner_name = (payload.get("summoner_name") or "").strip()
    if not summoner_name:
        return fail("缺少 summoner_name", code="validation")
    if not display_name:
        display_name = summoner_name

    sgp_resolved = None
    if sgp_opt:
        sgp_resolved, err = _resolve_sgp_server_or_fail(sgp_opt)
        if err:
            return fail(err, code="validation")

    try:
        res = bind_summoner_lcu(
            DB_PATH,
            SETTINGS,
            display_name=display_name,
            summoner_name=summoner_name,
            region=region,
            favorite_lane=lane,
            sgp_server_id=sgp_resolved,
        )
    except Exception as e:
        logger.warning("绑定失败: %s", e)
        return fail(f"LCU 调用失败: {e}", code="lcu", status=502)

    if not res.get("ok"):
        return fail(res.get("error", "绑定失败"), code="bind")
    return ok(res)


@app.get("/api/users")
def api_list_users():
    with get_conn(DB_PATH) as conn:
        rows = list_users(conn)
    return ok(rows)


@app.get("/api/users/<int:user_id>")
def api_one_user(user_id: int):
    with get_conn(DB_PATH) as conn:
        u = get_user(conn, user_id)
    if not u:
        return fail("用户不存在", code="not_found", status=404)
    return ok(u)


@app.patch("/api/users/<int:user_id>")
def api_update_user(user_id: int):
    payload = request.get_json(silent=True) or {}
    display_name = (payload.get("display_name") or "").strip()
    if not display_name:
        return fail("missing display_name", code="validation")
    with get_conn(DB_PATH) as conn:
        u = update_user_display_name(conn, user_id, display_name)
    if not u:
        return fail("user not found", code="not_found", status=404)
    return ok(u)


@app.get("/api/users/lookup")
def api_users_lookup():
    """用游戏内 Riot ID（gameName + tagLine）反查本库 user_id 与整行记录。"""
    gn, tl = _game_tag_from_query()
    if not gn or not tl:
        return fail(
            "请提供 query：game_name + tag_line，或 riot_id（示例：riot_id=peacebishop%2375152）",
            code="validation",
        )
    with get_conn(DB_PATH) as conn:
        u = get_user_by_game_tag(conn, gn, tl)
    if not u:
        return fail(
            "库中无此游戏名+标签；请先绑定或执行「同步当前召唤师」。",
            code="not_found",
            status=404,
        )
    rid = f'{u.get("game_name") or gn}#{u.get("tag_line") or tl}'
    return ok({"riot_id": rid, "user_id": u["id"], "user": u})


@app.get("/api/users/stats")
def api_user_stats_by_riot():
    """个人统计：query 使用 game_name + tag_line 或 riot_id（无需知道 user_id）。"""
    gn, tl = _game_tag_from_query()
    if not gn or not tl:
        return fail(
            "请提供 game_name + tag_line，或 riot_id（与客户端展示一致，如 peacebishop#75152）",
            code="validation",
        )
    with get_conn(DB_PATH) as conn:
        u = get_user_by_game_tag(conn, gn, tl)
    if not u:
        return fail("未找到该召唤师；请先绑定。", code="not_found", status=404)
    data = analysis.personal_stats(
        DB_PATH,
        int(u["id"]),
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/users/trends")
def api_user_trends_by_riot():
    """滑动窗口胜率、连胜连败；query：riot_id 或 game_name+tag_line，mode，window"""
    gn, tl = _game_tag_from_query()
    if not gn or not tl:
        return fail(
            "请提供 game_name + tag_line，或 riot_id",
            code="validation",
        )
    window = int(request.args.get("window") or 20)
    with get_conn(DB_PATH) as conn:
        u = get_user_by_game_tag(conn, gn, tl)
    if not u:
        return fail("未找到该召唤师；请先绑定。", code="not_found", status=404)
    data = analysis.personal_trends(
        DB_PATH,
        int(u["id"]),
        mode_bucket=_mode_query_param(),
        window=window,
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/users/heroes")
def api_user_heroes_by_riot():
    """英雄统计：同上，query 参数。"""
    gn, tl = _game_tag_from_query()
    if not gn or not tl:
        return fail(
            "请提供 game_name + tag_line，或 riot_id（与客户端展示一致）",
            code="validation",
        )
    min_games = int(request.args.get("min_games") or 3)
    with get_conn(DB_PATH) as conn:
        u = get_user_by_game_tag(conn, gn, tl)
    if not u:
        return fail("未找到该召唤师；请先绑定。", code="not_found", status=404)
    data = analysis.hero_stats(
        DB_PATH,
        int(u["id"]),
        min_games=min_games,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/meta/game-modes")
def api_meta_game_modes():
    """玩法大类说明与 bucket 列表（供前端筛选）。"""
    return ok(game_modes.meta_response())


@app.get("/api/meta/tencent-servers")
def api_meta_tencent_servers():
    """腾讯大区 SGP ID 列表（仅含已配置 matchHistory 的项），供手动绑定下拉框。"""
    table = load_league_servers_table(SETTINGS)
    zh: dict[str, str] = {}
    path = league_servers_json_path(SETTINGS)
    if path.is_file():
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            zh = (data.get("serverNames") or {}).get("zh-CN") or {}
        except (OSError, json.JSONDecodeError):
            pass
    rows: list[dict[str, str]] = []
    for sid in sorted(table.keys()):
        sid_u = str(sid).upper()
        if not sid_u.startswith("TENCENT_"):
            continue
        if not match_history_base_from_table(table, sid_u):
            continue
        rows.append({"id": sid_u, "label": zh.get(sid_u) or zh.get(sid) or sid_u})
    return ok(rows)


@app.get("/api/meta/champions-played")
def api_meta_champions_played():
    """已绑定玩家使用过的英雄列表（含全局出场次数），随 mode 筛选玩法桶。"""
    data = analysis.distinct_played_champions(
        DB_PATH,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/heroes/by-champion")
def api_heroes_by_champion():
    """指定英雄：各绑定玩家在该英雄上的战绩汇总。"""
    raw = request.args.get("champion_id")
    if raw is None or str(raw).strip() == "":
        return fail("缺少 champion_id", code="validation", status=400)
    try:
        champion_id = int(raw)
    except ValueError:
        return fail("champion_id 须为整数", code="validation", status=400)
    min_games = max(int(request.args.get("min_games") or 1), 1)
    data = analysis.hero_player_breakdown(
        DB_PATH,
        champion_id,
        min_games=min_games,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


def _lcu_info_payload():
    """Build dict for /api/lcu/info or HTML page."""
    lcu_cfg = SETTINGS.get("lcu") or {}
    configured = (lcu_cfg.get("lockfile_path") or "").strip()
    info = read_lcu_connection_info(configured or None)
    return {
        "explain": "LCU is local 127.0.0.1 HTTPS. LeagueAkari reads LeagueClientUx.exe cmdline (--app-port, --remoting-auth-token); lockfile is optional.",
        "lockfile_configured": configured or "(empty = try process scan first)",
        **info,
    }


@app.get("/lcu-info")
def lcu_info_browser_page():
    """
    Same as /api/lcu/info?format=html but path has no /api/ — some extensions block /api/* and show a blank tab.
    """
    try:
        return _lcu_info_html_page(_lcu_info_payload(), None, 200)
    except FileNotFoundError as e:
        return _lcu_info_html_page(None, str(e), 503)
    except Exception as e:
        logger.warning("LCU info HTML failed: %s", e)
        return _lcu_info_html_page(None, str(e), 502)


@app.get("/api/lcu/info")
def api_lcu_info():
    """JSON by default; add ?format=html for a normal web page."""
    want_html = request.args.get("format", "").lower() in ("html", "1", "true")
    try:
        payload = _lcu_info_payload()
        if want_html:
            return _lcu_info_html_page(payload, None, 200)
        return ok(payload)
    except FileNotFoundError as e:
        if want_html:
            return _lcu_info_html_page(None, str(e), 503)
        return fail(str(e), code="lcu_lockfile", status=503)
    except Exception as e:
        logger.warning("LCU info failed: %s", e)
        if want_html:
            return _lcu_info_html_page(None, str(e), 502)
        return fail(str(e), code="lcu", status=502)


@app.get("/api/lcu/preview")
def api_lcu_preview():
    """
    仅读取 LCU，不入库：返回当前登录召唤师 + 战绩列表首页摘要。
    用于确认客户端已连通且能拉到对局记录（无需先绑定数据库用户）。
    """
    lcu_cfg = SETTINGS.get("lcu") or {}
    try:
        client = LcuClient(
            lockfile_path=lcu_cfg.get("lockfile_path") or None,
            timeout=float(lcu_cfg.get("timeout_seconds") or 15),
            verify_ssl=bool(lcu_cfg.get("verify_ssl")),
        )
        summoner = client.get_current_summoner()
        puuid = summoner.get("puuid")
        if not puuid:
            return fail("LCU 返回的召唤师信息缺少 puuid", code="lcu", status=502)
        beg = int(request.args.get("beg") or 0)
        cnt = min(max(int(request.args.get("count") or 20), 1), 50)
        end = beg + cnt - 1
        mh = client.get_match_history_page(puuid, beg, end)
        games_wrap = (mh or {}).get("games") or {}
        raw_games = games_wrap.get("games") or []
        lite = []
        for g in raw_games:
            lite.append(
                {
                    "gameId": g.get("gameId"),
                    "gameCreation": g.get("gameCreation"),
                    "queueId": g.get("queueId"),
                    "gameMode": g.get("gameMode"),
                    "mapId": g.get("mapId"),
                }
            )
        return ok(
            {
                "summoner": {
                    "displayName": summoner.get("displayName"),
                    "gameName": summoner.get("gameName"),
                    "tagLine": summoner.get("tagLine"),
                    "puuid": puuid,
                },
                "begIndex": beg,
                "endIndex": end,
                "returned_count": len(lite),
                "games": lite,
            }
        )
    except Exception as e:
        logger.warning("LCU preview 失败: %s", e)
        return fail(f"LCU 不可用: {e}", code="lcu", status=502)


@app.get("/api/lcu/preview-pagination")
def api_lcu_preview_pagination():
    """
    对比同一 puuid 下 begIndex=0 与 begIndex=page_size 的两页摘要 gameId，
    用于验证客户端是否真正支持分页（若两页 gameId 集合相同则为重复页）。
    """
    lcu_cfg = SETTINGS.get("lcu") or {}
    sync_cfg = SETTINGS.get("sync") or {}
    page_size = min(max(int(request.args.get("page_size") or sync_cfg.get("page_size") or 20), 5), 50)
    try:
        client = LcuClient(
            lockfile_path=lcu_cfg.get("lockfile_path") or None,
            timeout=float(lcu_cfg.get("timeout_seconds") or 15),
            verify_ssl=bool(lcu_cfg.get("verify_ssl")),
        )
        summoner = client.get_current_summoner()
        puuid = summoner.get("puuid")
        if not puuid:
            return fail("LCU 返回的召唤师信息缺少 puuid", code="lcu", status=502)

        def lite_ids(beg: int) -> list[int]:
            end = beg + page_size - 1
            mh = client.get_match_history_page(puuid, beg, end)
            raw = ((mh or {}).get("games") or {}).get("games") or []
            out: list[int] = []
            for g in raw:
                gid = int(g.get("gameId") or 0)
                if gid:
                    out.append(gid)
            return out

        first = lite_ids(0)
        second = lite_ids(page_size)
        set_a, set_b = set(first), set(second)
        return ok(
            {
                "puuid": puuid,
                "page_size": page_size,
                "first_page_beg_end": [0, page_size - 1],
                "second_page_beg_end": [page_size, page_size * 2 - 1],
                "first_game_ids": first,
                "second_game_ids": second,
                "sets_identical": set_a == set_b and len(first) > 0,
                "second_is_subset_of_first": set_b <= set_a and len(second) > 0,
                "interpretation": (
                    "若 sets_identical 或 second_is_subset_of_first 为 true，说明增大 begIndex 仍得到已出现过的对局，"
                    "同步时多页会持续重复计数；请增大 sync.page_size 单次多拉，或使用其它数据源。"
                ),
            }
        )
    except Exception as e:
        logger.warning("LCU preview-pagination 失败: %s", e)
        return fail(f"LCU 不可用: {e}", code="lcu", status=502)


def _is_reasonable_image_blob(blob: bytes) -> bool:
    if len(blob) < 64:
        return False
    return blob[:8] == b"\x89PNG\r\n\x1a\n" or blob[:2] == b"\xff\xd8"


def _champion_icon_cache_dir() -> Path | None:
    """默认 database 同级 champion_icons/；可在 settings champion_icon_cache 中关闭或改路径。"""
    cc = SETTINGS.get("champion_icon_cache") or {}
    if cc.get("enabled") is False:
        return None
    custom = (cc.get("directory") or "").strip()
    if custom:
        return Path(custom).expanduser().resolve()
    return database_abs_path(SETTINGS).parent / "champion_icons"


def _read_champion_icon_cache(cid: int) -> bytes | None:
    base = _champion_icon_cache_dir()
    if base is None:
        return None
    path = base / f"{cid}.png"
    try:
        if not path.is_file():
            return None
        data = path.read_bytes()
        if not _is_reasonable_image_blob(data):
            return None
        return data
    except OSError:
        return None


def _save_champion_icon_cache(cid: int, blob: bytes) -> None:
    if not _is_reasonable_image_blob(blob):
        return
    base = _champion_icon_cache_dir()
    if base is None:
        return
    try:
        base.mkdir(parents=True, exist_ok=True)
        target = base / f"{cid}.png"
        tmp = base / f".{cid}.png.tmp"
        tmp.write_bytes(blob)
        tmp.replace(target)
    except OSError as e:
        logger.debug("英雄头像缓存写入失败 cid=%s: %s", cid, e)


def _parse_champion_icon_norm(norm: str) -> int | None:
    m = re.fullmatch(r"v1/champion-icons/(\d+)\.png", norm.replace("\\", "/").strip("/"), flags=re.I)
    return int(m.group(1)) if m else None


def _parse_champion_icon_id(cid_raw: str) -> int | None:
    """接受 '157'、'157.png'（兼容旧前端 URL）。"""
    raw = (cid_raw or "").strip()
    if len(raw) > 40:
        return None
    if raw.lower().endswith(".png"):
        raw = raw[:-4].strip()
    try:
        v = int(raw)
    except ValueError:
        return None
    return v if v > 0 else None


def _champion_icon_cdn_response_for_norm(norm: str):
    """仅匹配 LeagueAkari 路径 v1/champion-icons/<id>.png。"""
    cid = _parse_champion_icon_norm(norm)
    if cid is None:
        return None
    champ_dir = database_abs_path(SETTINGS).parent
    keys = load_or_fetch_icon_key_map(champ_dir)
    return _champion_icon_from_cdn(cid, keys)


def _serve_lcu_game_data_asset(norm: str):
    """
    拉取 /lol-game-data/assets/{norm}；LCU 不可用或非 200 时，英雄头像走 CDN（与 Akari 路径一致）。
    英雄头像命中本地缓存则直接返回（首次从 LCU/CDN 写入 champion_icons/）。
    norm 须已校验：以 v1/ 开头、无遍历。
    """
    icon_cid = _parse_champion_icon_norm(norm)
    if icon_cid is not None:
        cached = _read_champion_icon_cache(icon_cid)
        if cached is not None:
            return Response(
                cached,
                status=200,
                mimetype="image/png",
                headers={"Cache-Control": "public, max-age=604800"},
            )

    lcu_cfg = SETTINGS.get("lcu") or {}
    try:
        client = LcuClient(
            lockfile_path=lcu_cfg.get("lockfile_path") or None,
            timeout=float(lcu_cfg.get("timeout_seconds") or 25),
            verify_ssl=bool(lcu_cfg.get("verify_ssl")),
        )
        r = client.get_asset(f"/lol-game-data/assets/{norm}")
        if r.status_code == 200 and r.content:
            body = r.content
            if icon_cid is not None and _is_reasonable_image_blob(body):
                _save_champion_icon_cache(icon_cid, body)
            ct = (r.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()
            return Response(body, status=200, mimetype=ct)
        fb = _champion_icon_cdn_response_for_norm(norm)
        if fb is not None:
            return fb
        ct = (r.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()
        return Response(r.content or b"", status=r.status_code, mimetype=ct)
    except FileNotFoundError as e:
        logger.info("LCU 资源代理：客户端未就绪 — %s", e)
        fb = _champion_icon_cdn_response_for_norm(norm)
        if fb is not None:
            return fb
        return fail("LCU 不可用（请先启动并登录英雄联盟客户端）", code="lcu", status=503)
    except Exception as e:
        logger.warning("LCU game-data 代理失败: %s", e)
        fb = _champion_icon_cdn_response_for_norm(norm)
        if fb is not None:
            return fb
        return fail(f"LCU 资源获取失败: {e}", code="lcu", status=502)


def _champion_icon_from_cdn(cid: int, keys: dict[int, str]) -> Response:
    """服务端拉取 CDN 图片再返回，避免 <img> 对 302 / 路由后缀兼容性差。"""
    candidates: list[str] = []
    ik = keys.get(cid)
    if ik:
        u = ddragon_champion_icon_url(cid, ik)
        if u:
            candidates.append(u)
    candidates.append(communitydragon_champion_icon_url(cid))

    for url in candidates:
        try:
            r = requests.get(url, timeout=18)
            if r.status_code != 200 or not r.content or len(r.content) < 64:
                continue
            blob = r.content
            if blob[:8] != b"\x89PNG\r\n\x1a\n" and blob[:2] != b"\xff\xd8":
                continue
            ct = (r.headers.get("Content-Type") or "image/png").split(";")[0].strip()
            if "image" not in ct.lower() and "octet-stream" not in ct.lower():
                ct = "image/png"
            _save_champion_icon_cache(cid, blob)
            return Response(
                blob,
                status=200,
                mimetype=ct,
                headers={"Cache-Control": "public, max-age=86400"},
            )
        except Exception as e:
            logger.debug("英雄图标 CDN 失败 %s: %s", url, e)

    return fail(
        "无法加载头像：请启动英雄联盟客户端，或检查网络能否访问 Data Dragon / Community Dragon",
        code="icon_unavailable",
        status=502,
    )


@app.get("/api/champion-icon/<cid>")
def api_champion_icon(cid: str):
    """
    兼容旧链接；逻辑与 LeagueAkari 一致，委托给 /api/lcu/game-data/assets/v1/champion-icons/<id>.png。
    """
    id_i = _parse_champion_icon_id(cid)
    if id_i is None:
        return fail("无效英雄 ID", code="validation", status=404)
    return _serve_lcu_game_data_asset(f"v1/champion-icons/{id_i}.png")


@app.get("/api/lcu/game-data/assets/<path:asset_path>")
def api_lcu_game_data_asset(asset_path: str):
    """
    代理 LCU 游戏资源（与 LeagueAkari ChampionIcon 一致）：
    GET /lol-game-data/assets/v1/champion-icons/<id>.png
    前端使用：/api/lcu/game-data/assets/v1/champion-icons/157.png
    需本机客户端已启动；限 v1/ 前缀以防路径遍历。
    """
    if ".." in asset_path or "\\" in asset_path or asset_path.startswith("/"):
        return fail("非法资源路径", code="validation", status=400)
    norm = asset_path.replace("\\", "/").strip("/")
    if not norm.startswith("v1/"):
        return fail("仅允许 lol-game-data/assets/v1/ 下的资源", code="forbidden", status=403)
    if len(norm) > 512:
        return fail("路径过长", code="validation", status=400)

    return _serve_lcu_game_data_asset(norm)


@app.post("/api/sync/current")
def api_sync_current():
    """
    绑定当前 LCU 登录账号并立即同步战绩（客户端需已打开并登录）。
    body 可选：display_name, party_only（默认读配置，单人统计建议 false）, max_games, favorite_lane, region
    """
    payload = request.get_json(silent=True) or {}
    party_only = payload.get("party_only")
    if party_only is None:
        party_only = bool((SETTINGS.get("sync") or {}).get("party_only", True))
    else:
        party_only = bool(party_only)
    max_games = payload.get("max_games")
    max_games_i = int(max_games) if max_games is not None else None
    dn = (payload.get("display_name") or "").strip() or None
    lane = (payload.get("favorite_lane") or "").strip() or None
    reg = (payload.get("region") or "").strip() or None

    try:
        bind_res = bind_current_summoner_lcu(
            DB_PATH,
            SETTINGS,
            display_name=dn,
            favorite_lane=lane,
            region=reg,
        )
    except Exception as e:
        logger.warning("绑定当前召唤师失败: %s", e)
        return fail(f"LCU 调用失败: {e}", code="lcu", status=502)
    if not bind_res.get("ok"):
        return fail(bind_res.get("error", "绑定失败"), code="bind")

    try:
        sync_res = sync_user_matches(
            DB_PATH,
            SETTINGS,
            bind_res["puuid"],
            max_games=max_games_i,
            party_only=party_only,
        )
    except Exception as e:
        logger.warning("同步失败: %s", e)
        return fail(f"同步失败: {e}", code="sync", status=502)

    return ok({"bind": bind_res, "sync": sync_res})


@app.post("/api/sync")
def api_sync():
    """触发战绩同步：默认同步所有已绑定账号（逐个 puuid）。body 可传 party_only:false 拉取全部对局；older_only:true 只补更早对局。"""
    payload = request.get_json(silent=True) or {}
    uid = payload.get("user_id")
    max_games = payload.get("max_games")
    sync_opts = _match_sync_kwargs(payload)

    with get_conn(DB_PATH) as conn:
        users = list_users(conn)
    if not users:
        return fail("请先绑定至少一名好友账号", code="validation")

    targets = users
    if uid is not None:
        targets = [u for u in users if int(u["id"]) == int(uid)]
        if not targets:
            return fail("指定的 user_id 不存在", code="not_found", status=404)
    else:
        gn, tl = _game_tag_from_payload(payload)
        if gn and tl:
            with get_conn(DB_PATH) as conn:
                u = get_user_by_game_tag(conn, gn, tl)
            if not u:
                return fail(
                    "未找到该游戏名+标签；请确认已绑定（与客户端 Riot ID 一致）",
                    code="not_found",
                    status=404,
                )
            targets = [u]

    results = []
    max_games_i = int(max_games) if max_games is not None else None

    for u in targets:
        try:
            r = sync_user_matches(
                DB_PATH,
                SETTINGS,
                u["puuid"],
                max_games=max_games_i,
                **sync_opts,
            )
            r["display_name"] = u["display_name"]
            results.append(r)
        except Exception as e:
            logger.warning("同步用户 %s 失败: %s", u["id"], e)
            err = str(e)
            if "locked" in err.lower():
                err = (
                    "database is locked：数据库正被其它请求占用。"
                    "请关闭 DB 浏览器、避免同时全员同步与浏览统计，重启后端后再试。"
                )
            results.append({"ok": False, "display_name": u["display_name"], "error": err})

    return ok({"results": results})


@app.post("/api/cache/sync")
def api_cache_sync():
    """
    按正式同步流程拉取一名或多名已绑定玩家的战绩，但新入库的对局一律为会话缓存（ephemeral），不计入统计，
    关闭后端进程时删除。参数与 POST /api/sync 相同：riot_id / user_id / party_only / max_games / older_only 等；留空账号则对全员逐个缓存。
    """
    payload = request.get_json(silent=True) or {}
    uid = payload.get("user_id")
    max_games = payload.get("max_games")
    sync_opts = _match_sync_kwargs(payload)

    with get_conn(DB_PATH) as conn:
        users = list_users(conn)
    if not users:
        return fail("请先绑定至少一名好友账号", code="validation")

    targets = users
    if uid is not None:
        targets = [u for u in users if int(u["id"]) == int(uid)]
        if not targets:
            return fail("指定的 user_id 不存在", code="not_found", status=404)
    else:
        gn, tl = _game_tag_from_payload(payload)
        if gn and tl:
            with get_conn(DB_PATH) as conn:
                u = get_user_by_game_tag(conn, gn, tl)
            if not u:
                return fail(
                    "未找到该游戏名+标签；请确认已绑定（与客户端 Riot ID 一致）",
                    code="not_found",
                    status=404,
                )
            targets = [u]

    results = []
    max_games_i = int(max_games) if max_games is not None else None

    for u in targets:
        try:
            r = sync_user_matches(
                DB_PATH,
                SETTINGS,
                u["puuid"],
                max_games=max_games_i,
                cache_sync=True,
                **sync_opts,
            )
            r["display_name"] = u["display_name"]
            results.append(r)
        except Exception as e:
            logger.warning("缓存同步用户 %s 失败: %s", u["id"], e)
            err = str(e)
            if "locked" in err.lower():
                err = (
                    "database is locked：数据库正被其它请求占用。"
                    "请关闭 DB 浏览器、避免同时全员同步与浏览统计，重启后端后再试。"
                )
            results.append({"ok": False, "display_name": u["display_name"], "error": err})

    return ok({"results": results, "cache_sync": True})


@app.get("/api/users/<int:user_id>/stats")
def api_user_stats(user_id: int):
    data = analysis.personal_stats(
        DB_PATH,
        user_id,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/users/<int:user_id>/trends")
def api_user_trends(user_id: int):
    window = int(request.args.get("window") or 20)
    data = analysis.personal_trends(
        DB_PATH,
        user_id,
        mode_bucket=_mode_query_param(),
        window=window,
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/users/<int:user_id>/activity")
def api_user_activity(user_id: int):
    recent_days = int(request.args.get("recent_days") or 7)
    data = analysis.personal_activity(
        DB_PATH,
        user_id,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        recent_days=recent_days,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/users/<int:user_id>/recent-matches")
def api_user_recent_matches(user_id: int):
    limit = int(request.args.get("limit") or 40)
    data = analysis.personal_recent_matches(
        DB_PATH,
        user_id,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        limit=limit,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/stats/duo")
def api_stats_duo():
    """
    同队统计；query：user_a、user_b 为 user.id。
    可选 champion_id：两人同队且其中至少一人使用该英雄；
    champion_id_a / champion_id_b：仅统计 A 或 B 玩该英雄的同队局。
    """
    try:
        ua = int(request.args.get("user_a") or request.args.get("user_id_a") or 0)
        ub = int(request.args.get("user_b") or request.args.get("user_id_b") or 0)
    except ValueError:
        return fail("user_a / user_b 无效", code="validation")
    if ua <= 0 or ub <= 0:
        return fail("请提供 user_a 与 user_b（绑定用户的数字 id）", code="validation")
    mode = game_modes.normalize_mode_arg(request.args.get("mode") or "sr_like")

    def _opt_cid(key: str) -> int | None:
        raw = request.args.get(key)
        if raw is None or str(raw).strip() == "":
            return None
        return int(raw)

    try:
        cid = _opt_cid("champion_id")
        cid_a = _opt_cid("champion_id_a")
        cid_b = _opt_cid("champion_id_b")
    except ValueError:
        return fail("champion_id 须为整数", code="validation")

    recent_limit = int(request.args.get("recent_limit") or 15)
    data = analysis.duo_same_team_stats(
        DB_PATH,
        ua,
        ub,
        mode_bucket=mode,
        include_ephemeral=_include_ephemeral_query(),
        champion_id=cid,
        champion_id_a=cid_a,
        champion_id_b=cid_b,
        recent_limit=recent_limit,
        **_time_filter_kwargs(),
    )
    if not data.pop("ok", True):
        return fail(str(data.get("error") or "失败"), code="validation")
    return ok(data)


_RANKING_KINDS = frozenset(
    {
        "winrate",
        "mvp",
        "kda",
        "avg_damage",
        "avg_gold",
        "avg_damage_taken",
        "avg_kills",
        "avg_deaths",
        "avg_assists",
    }
)


@app.get("/api/rankings")
def api_rankings():
    kind = (request.args.get("kind") or "winrate").lower()
    if kind not in _RANKING_KINDS:
        kind = "winrate"
    limit = int(request.args.get("limit") or 20)
    data = analysis.rankings(
        DB_PATH,
        kind=kind,
        limit=limit,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/rankings/metric-boxplots")
def api_rankings_metric_boxplots():
    """队内各玩家单场指标箱线图数据（与排行榜同玩法 / 时间 / 是否含缓存局）。"""
    min_g = max(1, int(request.args.get("min_games") or 3))
    data = analysis.rankings_metric_boxplots(
        DB_PATH,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        min_games=min_g,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/lane-performance")
def api_lane_performance():
    """召唤师峡谷分路表现：各玩家在哪条分路胜率更高（不按其它玩法分桶）。"""
    min_g = max(1, int(request.args.get("min_games_per_lane") or request.args.get("min_games") or 3))
    data = analysis.lane_performance_stats(
        DB_PATH,
        min_games_per_lane=min_g,
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/random-draft/config")
def api_random_draft_config():
    """随机开黑：自定义添加 / ban 配置与全英雄选项。"""
    champion_names = random_draft.load_champion_names(DB_PATH.parent)
    return ok(
        {
            "lanes": list(random_draft.SR_CANONICAL_LANES),
            "config": random_draft.load_custom_config(),
            "all_champions": random_draft.all_champions(champion_names),
        }
    )


@app.put("/api/random-draft/config")
def api_random_draft_save_config():
    payload = request.get_json(silent=True) or {}
    saved = random_draft.save_custom_config(payload.get("config") if isinstance(payload.get("config"), dict) else payload)
    return ok({"config": saved})


@app.get("/api/random-draft/pools")
def api_random_draft_pools():
    source = request.args.get("source") or "static"
    champion_names = random_draft.load_champion_names(DB_PATH.parent)
    pools = random_draft.build_lane_pools(
        DB_PATH,
        source=source,
        champion_names=champion_names,
        custom_config=random_draft.load_custom_config(),
        include_custom_additions=_bool_query_arg("include_custom_additions", True),
        include_custom_bans=_bool_query_arg("include_custom_bans", True),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(
        {
            "source": source,
            "lanes": list(random_draft.SR_CANONICAL_LANES),
            "pools": pools,
            "pool_sizes": {lane: len(pools.get(lane, [])) for lane in random_draft.SR_CANONICAL_LANES},
        }
    )


@app.post("/api/random-draft/pools/opgg-refresh")
def api_random_draft_opgg_refresh():
    payload = request.get_json(silent=True) or {}
    try:
        min_pick_rate = float(payload.get("min_pick_rate", 0.0005))
        min_role_rate = float(payload.get("min_role_rate", 0.10))
    except (TypeError, ValueError):
        return fail("min_pick_rate / min_role_rate 须为数字", code="validation")
    if min_pick_rate < 0 or min_role_rate < 0:
        return fail("min_pick_rate / min_role_rate 不能为负数", code="validation")
    try:
        data = random_draft.update_static_lane_pools_from_opgg(
            region=str(payload.get("region") or "global"),
            mode=str(payload.get("mode") or "ranked"),
            tier=str(payload.get("tier") or "platinum_plus"),
            version=str(payload.get("version")).strip() if payload.get("version") else None,
            min_pick_rate=min_pick_rate,
            min_role_rate=min_role_rate,
        )
    except Exception as e:
        logger.warning("OPGG random draft pool refresh failed: %s", e)
        return fail(f"OPGG 更新失败: {e}", code="opgg_refresh", status=502)
    return ok(data)


@app.post("/api/random-draft/roll")
def api_random_draft_roll():
    payload = request.get_json(silent=True) or {}
    raw_user_ids = payload.get("user_ids") or []
    if raw_user_ids and not isinstance(raw_user_ids, list):
        return fail("user_ids 须为数组", code="validation")
    try:
        user_ids = [int(x) for x in raw_user_ids]
        pick_count = int(payload.get("pick_count") or 3)
        data = random_draft.roll_random_draft(
            DB_PATH,
            source=str(payload.get("source") or "static"),
            player_ids=user_ids,
            pick_count=pick_count,
            champion_names=random_draft.load_champion_names(DB_PATH.parent),
            custom_config=random_draft.load_custom_config(),
            include_custom_additions=_bool_payload_arg(payload, "include_custom_additions", True),
            include_custom_bans=_bool_payload_arg(payload, "include_custom_bans", True),
            include_ephemeral=_bool_payload_arg(payload, "include_ephemeral", False),
            draft_mode=str(payload.get("draft_mode") or "random"),
            **_time_filter_kwargs_from_payload(payload),
        )
    except ValueError as e:
        return fail(str(e), code="validation")
    return ok(data)


@app.get("/api/users/<int:user_id>/heroes")
def api_user_heroes(user_id: int):
    min_games = int(request.args.get("min_games") or 3)
    data = analysis.hero_stats(
        DB_PATH,
        user_id,
        min_games=min_games,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/party-stats")
def api_party():
    min_games = int(request.args.get("min_games") or 5)
    data = analysis.party_stats(
        DB_PATH,
        min_games=min_games,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/fun/war-criminal-ranking")
def api_fun_war_criminal():
    min_games = int(request.args.get("min_games") or 8)
    limit = int(request.args.get("limit") or 20)
    data = fun_analysis.war_criminal_ranking(
        DB_PATH,
        min_games=min_games,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        limit=limit,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/fun/carry-me-ranking")
def api_fun_carry_me():
    min_wins = int(request.args.get("min_wins") or 5)
    limit = int(request.args.get("limit") or 20)
    data = fun_analysis.carry_me_ranking(
        DB_PATH,
        min_wins=min_wins,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        limit=limit,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/fun/feed-index")
def api_fun_feed():
    min_games = int(request.args.get("min_games") or 8)
    threshold = int(request.args.get("deaths_threshold") or 8)
    limit = int(request.args.get("limit") or 20)
    data = fun_analysis.feed_index_ranking(
        DB_PATH,
        min_games=min_games,
        deaths_feed_threshold=threshold,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        limit=limit,
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/fun/lane-conflicts")
def api_fun_lane_conflicts():
    data = fun_analysis.lane_conflict_stats(
        DB_PATH,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    return ok(data)


@app.get("/api/fun/streaks")
def api_fun_streaks():
    raw = request.args.get("user_ids") or ""
    try:
        user_ids = [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return fail("user_ids 应为逗号分隔数字", code="validation")
    data = fun_analysis.party_streaks_for_users(
        DB_PATH,
        user_ids,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    if not data.pop("ok", True):
        return fail(str(data.get("error") or "参数错误"), code="validation")
    return ok(data)


@app.get("/api/fun/duo-synergy")
def api_fun_duo_synergy():
    try:
        ua = int(request.args.get("user_a") or 0)
        ub = int(request.args.get("user_b") or 0)
    except ValueError:
        return fail("user_a / user_b 无效", code="validation")
    if ua <= 0 or ub <= 0:
        return fail("请提供 user_a 与 user_b", code="validation")
    mode = game_modes.normalize_mode_arg(request.args.get("mode") or "sr_like")
    data = fun_analysis.duo_synergy_extended(
        DB_PATH,
        ua,
        ub,
        mode_bucket=mode,
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    if not data.pop("ok", True):
        return fail(str(data.get("error") or "失败"), code="validation")
    return ok(data)


@app.get("/api/fun/duo-debt")
def api_fun_duo_debt():
    try:
        ua = int(request.args.get("user_a") or 0)
        ub = int(request.args.get("user_b") or 0)
    except ValueError:
        return fail("user_a / user_b 无效", code="validation")
    if ua <= 0 or ub <= 0:
        return fail("请提供 user_a 与 user_b", code="validation")
    data = fun_analysis.duo_debt_metrics(
        DB_PATH,
        ua,
        ub,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    if not data.pop("ok", True):
        return fail(str(data.get("error") or "失败"), code="validation")
    return ok(data)


@app.get("/api/fun/squad-stats")
def api_fun_squad_stats():
    raw = request.args.get("user_ids") or ""
    try:
        user_ids = [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return fail("user_ids 无效", code="validation")
    sid = request.args.get("squad_id")
    if sid is not None and str(sid).strip() != "":
        try:
            squad_id = int(sid)
        except ValueError:
            return fail("squad_id 无效", code="validation")
        with get_conn(DB_PATH) as conn:
            squads = list_squads(conn)
        match = next((s for s in squads if s["id"] == squad_id), None)
        if not match:
            return fail("车队不存在", code="not_found")
        user_ids = match["user_ids"]
    data = fun_analysis.squad_game_stats(
        DB_PATH,
        user_ids,
        mode_bucket=_mode_query_param(),
        include_ephemeral=_include_ephemeral_query(),
        **_time_filter_kwargs(),
    )
    if not data.pop("ok", True):
        return fail(str(data.get("error") or "失败"), code="validation")
    return ok(data)


@app.get("/api/squads")
def api_squads_list():
    with get_conn(DB_PATH) as conn:
        rows = list_squads(conn)
    return ok({"squads": rows})


@app.post("/api/squads")
def api_squads_create():
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "我的车队").strip()
    uids = body.get("user_ids") or []
    if not isinstance(uids, list) or len(uids) < 2:
        return fail("user_ids 至少 2 个数字 id", code="validation")
    try:
        ids = [int(x) for x in uids]
    except (TypeError, ValueError):
        return fail("user_ids 须为数字数组", code="validation")
    with get_conn(DB_PATH) as conn:
        sid = create_squad(conn, name, ids)
        rows = list_squads(conn)
    squad = next((s for s in rows if s["id"] == sid), None)
    return ok({"squad": squad})


@app.delete("/api/squads/<int:squad_id>")
def api_squads_delete(squad_id: int):
    with get_conn(DB_PATH) as conn:
        ok_del = delete_squad(conn, squad_id)
    if not ok_del:
        return fail("车队不存在", code="not_found")
    return ok({"deleted": squad_id})


@app.get("/api/fun/daily-omen")
def api_fun_daily_omen():
    try:
        uid = int(request.args.get("user_id") or 0)
    except ValueError:
        return fail("user_id 无效", code="validation")
    if uid <= 0:
        return fail("请提供 user_id", code="validation")
    recent = int(request.args.get("recent") or 24)
    data = fun_analysis.daily_omen(
        DB_PATH,
        uid,
        include_ephemeral=_include_ephemeral_query(),
        recent_n=recent,
        **_time_filter_kwargs(),
    )
    data.pop("ok", None)
    return ok(data)


@app.get("/api/fun/highlights")
def api_fun_highlights():
    merge = (request.args.get("merge") or "1").lower() in ("1", "true", "yes")
    limit = min(max(int(request.args.get("limit") or 40), 1), 100)
    ie = _include_ephemeral_query()
    manual: list[dict[str, Any]] = []
    with get_conn(DB_PATH) as conn:
        manual = list_highlights(conn, limit=limit)
    out = {"manual": manual, "auto_multikills": [], "disclaimer": "名场面含手动标记与自动多杀扫描。"}
    if merge:
        scan = fun_analysis.multikill_scan(
            DB_PATH,
            limit=min(limit, 50),
            include_ephemeral=ie,
            **_time_filter_kwargs(),
        )
        out["auto_multikills"] = scan.get("items") or []
    return ok(out)


@app.post("/api/fun/highlights")
def api_fun_highlights_create():
    body = request.get_json(silent=True) or {}
    try:
        game_id = int(body.get("game_id") or 0)
    except (TypeError, ValueError):
        return fail("game_id 无效", code="validation")
    if game_id <= 0:
        return fail("请提供 game_id（对局 ID）", code="validation")
    tag = str(body.get("tag") or "名场面").strip()
    note = body.get("note")
    uid_opt = body.get("user_id")
    user_row_id = None
    if uid_opt is not None and str(uid_opt).strip() != "":
        try:
            user_row_id = int(uid_opt)
        except ValueError:
            return fail("user_id 无效", code="validation")
    with get_conn(DB_PATH) as conn:
        b = get_battle_by_game_id(conn, game_id)
        if not b:
            return fail("找不到该局（请先同步入库）", code="not_found")
        hid = insert_highlight(
            conn,
            battle_id=int(b["id"]),
            tag=tag,
            note=str(note) if note is not None else None,
            user_row_id=user_row_id,
            source="manual",
        )
    return ok({"id": hid, "game_id": game_id})


@app.delete("/api/fun/highlights/<int:hid>")
def api_fun_highlights_delete(hid: int):
    with get_conn(DB_PATH) as conn:
        gone = delete_highlight(conn, hid)
    if not gone:
        return fail("记录不存在", code="not_found")
    return ok({"deleted": hid})


@app.get("/api/fun/comeback-status")
def api_fun_comeback_stub():
    return ok(fun_analysis.comeback_stub())


@app.get("/api/overview")
def api_overview():
    mode = _mode_query_param()
    ie = _include_ephemeral_query()
    data = analysis.overview(DB_PATH, mode_bucket=mode, include_ephemeral=ie)
    fun = analysis.fun_extremes(DB_PATH, mode_bucket=mode, include_ephemeral=ie)
    data["fun"] = fun
    return ok(data)


@app.get("/api/battles")
def api_battles():
    page = max(int(request.args.get("page") or 1), 1)
    limit = min(max(int(request.args.get("limit") or 30), 1), 200)
    offset = (page - 1) * limit
    mode = _mode_query_param()
    ie = _include_ephemeral_query()
    tf = _time_filter_kwargs()
    with get_conn(DB_PATH) as conn:
        rows = query_battles_page(
            conn,
            limit=limit,
            offset=offset,
            mode_bucket=mode,
            include_ephemeral=ie,
            **tf,
        )
        total = count_battles(conn, mode_bucket=mode, include_ephemeral=ie, **tf)
    return ok(
        {
            "page": page,
            "limit": limit,
            "total": total,
            "items": rows,
            "mode_bucket": mode,
            "stats_include_ephemeral": ie,
        }
    )


@app.get("/api/battles/rich")
def api_battles_rich():
    """
    分页战绩卡片数据：每局含 battle + participants（battle_detail）。
    focus_user_id：优先将该绑定用户在局内的行作为 focus_participant；否则取该局首个 user_row_id 非空的行。
    """
    page = max(int(request.args.get("page") or 1), 1)
    limit = min(max(int(request.args.get("limit") or 20), 1), 200)
    offset = (page - 1) * limit
    raw_focus = request.args.get("focus_user_id")
    focus_uid: int | None = None
    if raw_focus is not None and str(raw_focus).strip() != "":
        try:
            focus_uid = int(raw_focus)
        except ValueError:
            focus_uid = None

    mode = _mode_query_param()
    ie = _include_ephemeral_query()
    tf = _time_filter_kwargs()

    with get_conn(DB_PATH) as conn:
        chunks = query_battles_rich_page(
            conn,
            limit=limit,
            offset=offset,
            mode_bucket=mode,
            include_ephemeral=ie,
            **tf,
        )
        total = count_battles(conn, mode_bucket=mode, include_ephemeral=ie, **tf)

    items: list[dict[str, Any]] = []
    for chunk in chunks:
        battle = chunk["battle"]
        parts: list[dict[str, Any]] = chunk["participants"]
        focus_p: dict[str, Any] | None = None
        if focus_uid is not None:
            for p in parts:
                if p.get("user_row_id") == focus_uid:
                    focus_p = p
                    break
        if focus_p is None:
            for p in parts:
                if p.get("user_row_id") is not None:
                    focus_p = p
                    break
        items.append({"battle": battle, "participants": parts, "focus_participant": focus_p})

    return ok(
        {
            "page": page,
            "limit": limit,
            "total": total,
            "items": items,
            "mode_bucket": mode,
            "mode_label": game_modes.MODE_BUCKET_LABELS.get(mode, mode),
            "stats_include_ephemeral": ie,
        }
    )


@app.get("/api/games/<int:game_id>/details")
def api_game_details(game_id: int):
    """单局：battle 摘要 + 已保存的 10 人明细；每人含扁平字段 + stats_json（LCU participants[].stats 全量）。"""
    with get_conn(DB_PATH) as conn:
        b = get_battle_by_game_id(conn, game_id)
        if not b:
            return fail("未找到该局；请先同步且确认 game_id 为 LCU 对局编号", code="not_found", status=404)
        parts = list_battle_details(conn, int(b["id"]))
    return ok({"battle": b, "participants": parts})


@app.post("/api/cache/game")
def api_cache_import_game():
    """
    按 LCU gameId 拉取单场并写入会话缓存（ephemeral=1）。
    不参与统计与导出；后端正常退出时自动删除。若该局已在永久库则拒绝。
    """
    payload = request.get_json(silent=True) or {}
    raw = payload.get("game_id")
    if raw is None:
        return fail("缺少 game_id", code="validation")
    try:
        gid_i = int(raw)
    except (TypeError, ValueError):
        return fail("game_id 无效", code="validation")
    try:
        r = import_game_ephemeral(DB_PATH, SETTINGS, gid_i)
    except Exception as e:
        logger.exception("会话缓存入库失败 game_id=%s", gid_i)
        return fail(str(e), code="lcu", status=502)
    if not r.get("ok"):
        return fail(r.get("error") or "缓存入库失败", code="cache", status=400)
    return ok(r)


@app.delete("/api/cache/games")
def api_cache_clear_all():
    """立即清空所有会话缓存局（无需等到进程退出）。"""
    with get_conn(DB_PATH) as conn:
        n = delete_ephemeral_battles(conn)
    return ok({"deleted_battles": n})


def _sanitize_share_messages(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        content = str(m.get("content") or "").strip()
        if not content:
            continue
        out.append({"role": str(role), "content": content})
    return out


@app.post("/api/llm/shares")
def api_llm_share_create():
    """
    保存当前 AI 对话并生成分享 token。Body: { messages, title?, meta? }
    返回 share_token、share_path（前端拼完整 URL）。
    """
    payload = request.get_json(silent=True) or {}
    clean = _sanitize_share_messages(payload.get("messages"))
    if not clean:
        return fail("messages 须包含至少一条有效 user/assistant 对话", code="validation")

    title = str(payload.get("title") or "").strip()
    if not title:
        first = next((m["content"] for m in clean if m["role"] == "user"), "AI 分析")
        title = first[:80] + ("…" if len(first) > 80 else "")

    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    with get_conn(DB_PATH) as conn:
        token = create_llm_share(conn, title=title, messages=clean, meta=meta)
    return ok({"share_token": token, "share_path": f"/share/{token}"})


@app.get("/api/llm/shares/<share_token>")
def api_llm_share_get(share_token: str):
    """读取已分享的 AI 对话（只读）。"""
    with get_conn(DB_PATH) as conn:
        row = get_llm_share(conn, share_token)
    if not row:
        return fail("分享不存在或已失效", code="not_found", status=404)
    return ok(row)


@app.get("/api/llm/status")
def api_llm_status():
    """LLM 是否已配置及当前模型/基址（不返回密钥）。"""
    return ok(llm_status_dict())


@app.get("/api/qq-bot/status")
def api_qq_bot_status():
    """QQ Bot 启用/运行状态（不返回 AppSecret）。"""
    return ok(qq_bot_status(SETTINGS))


@app.get("/api/qq-bot/conversations")
def api_qq_bot_conversations():
    """QQ Bot 内存会话快照（只读，不返回密钥）。"""
    return ok(qq_bot_conversations(SETTINGS))


@app.get("/api/llm/tools")
def api_llm_tools():
    """
    返回 OpenAI Chat Completions 请求体中 `tools` 字段应填入的数组：
    每项为 { "type": "function", "function": { "name", "description", "parameters" } }。
    """
    return ok({"tools": TOOL_DEFINITIONS})


@app.get("/api/llm/chat/spec")
def api_llm_chat_spec():
    """本服务对话接口的请求/响应形状说明（不含密钥）。"""
    return ok(
        {
            "endpoint": "POST /api/llm/chat",
            "upstream_format": "OpenAI Chat Completions（tools + tool_calls 循环由服务端代跑）",
            "request_body": {
                "messages": "必填，OpenAI 风格 role/content；可含 assistant.tool_calls 与 tool 角色回传",
                "time_range_override": "可选，合并进各工具查询：game_creation_from/to（毫秒）、mode、include_ephemeral",
                "system_prompt": "可选，覆盖默认系统提示",
                "debug": "可选 bool，为 true 时在成功响应中附带 debug_rounds",
            },
            "response_body": {
                "ok": "bool",
                "answer": "最终 assistant 文本",
                "debug_rounds": "仅 debug 时",
                "error": "失败时",
            },
            "tools_endpoint": "GET /api/llm/tools（响应 data.tools 即 OpenAI tools 数组）",
            "tool_count": len(TOOL_DEFINITIONS),
        }
    )


NIGHT_REPORT_SYSTEM_PROMPT = """
你是《LOL 战绩统计》的“今晚报告”生成器。你的任务是先调用本地战绩工具查询事实，再输出一份适合前端渲染的结构化 JSON。

硬性规则：
1. 必须先调用工具获取数据，不要凭空编造战绩、玩家、对局或奖项。
2. 最终回答只能是一个 JSON object，不要 Markdown，不要 ```json 代码块，不要额外解释。
3. 语气是轻松吐槽，可以有梗，但禁止人身攻击、羞辱外貌、现实身份攻击、脏话和过度嘲讽。
4. 时间范围和玩法口径来自 time_range_override；所有带范围/玩法参数的工具都要显式传入对应参数。
5. 如果样本很少或没有对局，仍输出同一 schema，并用 empty_state 解释。
6. 玩法名称必须按后端事实映射：queue_id=2400 或 game_mode=KIWI 是“海克斯大乱斗/极地大乱斗系”，禁止写成“斗魂竞技场”；queue_id=1700/1710/1750 或 game_mode=CHERRY 才是“斗魂竞技场”。

优先调用这些工具组合：
- stats_battles_rich：获取最近对局和参与者，构造时间线。
- stats_fun_highlights：获取名场面。
- stats_fun_war_criminal / stats_fun_feed_index / stats_fun_carry_me：生成轻松奖项。
- stats_rankings / stats_party / stats_list_users：补充玩家和队伍视角。

输出 schema_version 必须是 1，字段如下：
{
  "schema_version": 1,
  "hero": {
    "kicker": "短标签，例如 今晚报告",
    "title": "主标题",
    "subtitle": "一两句总结",
    "mood": "一句气氛描述"
  },
  "summary_metrics": [
    { "label": "指标名", "value": "展示值", "caption": "简短说明" }
  ],
  "timeline": [
    { "time": "HH:mm 或 第N局", "title": "节点标题", "body": "故事描述", "tone": "win|loss|chaos|highlight|neutral" }
  ],
  "awards": [
    { "title": "奖项名", "winner": "玩家名", "reason": "理由", "metric": "可选数据" }
  ],
  "player_spotlights": [
    { "player": "玩家名", "title": "小标题", "body": "一段描述", "stat": "可选数据" }
  ],
  "closing": { "title": "收尾标题", "body": "收尾文案" },
  "empty_state": { "title": "无数据标题", "body": "无数据说明" },
  "evidence": [
    {
      "anchor_key": "hero|timeline:0|award:0|spotlight:0|closing",
      "label": "例如 KDA / 伤害 / 战绩 / 排行",
      "value": "可展示的数字或简短结论",
      "detail": "这个吐槽或结论来自哪些局、工具或统计",
      "source": "stats_battles_rich 或其它工具名"
    }
  ]
}

evidence 用于前端显示“数据依据”：
- 每个 timeline / award / player_spotlight 尽量至少有 1 条对应的 evidence。
- anchor_key 必须对应前端段落：hero、timeline:0、award:0、spotlight:0、closing。
- evidence 只能描述工具查到的事实，不要为了梗而编数据。

数组数量建议：summary_metrics 3-5 个，timeline 3-8 个，awards 3-6 个，player_spotlights 2-5 个，evidence 4-12 个。
""".strip()


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(raw[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("LLM did not return a JSON object")
    return data


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _normalize_evidence(value: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in _as_list(value):
        if not isinstance(item, dict):
            continue
        anchor_key = str(item.get("anchor_key") or "").strip()
        if not anchor_key:
            continue
        out.append(
            {
                "anchor_key": anchor_key[:80],
                "label": str(item.get("label") or item.get("title") or "数据依据").strip()[:80],
                "value": str(item.get("value") or item.get("fact") or "").strip()[:160],
                "detail": str(item.get("detail") or item.get("body") or item.get("note") or "").strip()[:500],
                "source": str(item.get("source") or "").strip()[:80],
            }
        )
    return out[:16]


def _normalize_night_report(data: dict[str, Any]) -> dict[str, Any]:
    if int(data.get("schema_version") or 0) != 1:
        raise ValueError("night report schema_version must be 1")
    return {
        "schema_version": 1,
        "hero": _as_dict(data.get("hero")),
        "summary_metrics": _as_list(data.get("summary_metrics")),
        "timeline": _as_list(data.get("timeline")),
        "awards": _as_list(data.get("awards")),
        "player_spotlights": _as_list(data.get("player_spotlights")),
        "closing": _as_dict(data.get("closing")),
        "empty_state": _as_dict(data.get("empty_state")),
        "evidence": _normalize_evidence(data.get("evidence")),
    }


@app.post("/api/llm/night-report")
def api_llm_night_report():
    """生成结构化“今晚报告”：LLM 调用本地工具取数，最终只返回 JSON 数据供前端渲染。"""
    payload = request.get_json(silent=True) or {}
    tro = payload.get("time_range_override")
    debug = bool(payload.get("debug"))
    tone = str(payload.get("tone") or "light_roast").strip() or "light_roast"

    messages = [
        {
            "role": "user",
            "content": (
                "请生成一份“今晚报告”。"
                f" tone={tone}。"
                " 先调用工具查询数据，最后严格输出符合 schema_version=1 的 JSON。"
            ),
        }
    ]

    try:
        out = run_llm_chat_turns(
            messages,
            time_range_override=tro if isinstance(tro, dict) else None,
            system_prompt=NIGHT_REPORT_SYSTEM_PROMPT,
            debug=debug,
            http_get=flask_test_client_getter(app),
        )
    except requests.HTTPError as e:
        logger.warning("night report LLM HTTPError: %s", e)
        return jsonify({"ok": False, "error": f"上游 LLM 请求失败: {e}", "code": "llm_upstream"}), 502
    except LlmUpstreamError as e:
        logger.warning("night report LLM upstream error: %s", e)
        return jsonify({"ok": False, "error": str(e), "code": "llm_upstream"}), 502
    except Exception as e:
        logger.warning("night report LLM failed: %s", e)
        return jsonify({"ok": False, "error": str(e), "code": "llm"}), 502

    if not out.get("ok"):
        error = str(out.get("error") or "LLM 生成失败")
        code = "llm_config" if "API_KEY" in error or "api_key" in error.lower() else "llm"
        status = 503 if code == "llm_config" else 500
        return jsonify({"ok": False, "error": error, "code": code}), status

    raw_answer = str(out.get("answer") or "").strip()
    try:
        report = _normalize_night_report(_extract_json_object(raw_answer))
    except Exception as e:
        return jsonify(
            {
                "ok": False,
                "error": f"LLM 未返回可解析的今晚报告 JSON: {e}",
                "code": "llm_json",
                "raw_answer": raw_answer,
            }
        ), 502

    body: dict[str, Any] = {"ok": True, "data": report, "raw_answer": raw_answer}
    if debug and out.get("debug_rounds") is not None:
        body["debug_rounds"] = out.get("debug_rounds")
    return jsonify(body)


@app.post("/api/night-reports")
def api_night_reports_create():
    payload = request.get_json(silent=True) or {}
    report_raw = payload.get("report")
    if not isinstance(report_raw, dict):
        return fail("report 必须是对象", code="validation")
    try:
        report = _normalize_night_report(report_raw)
    except Exception as e:
        return fail(f"report 格式不正确: {e}", code="validation")
    query = payload.get("query")
    if query is not None and not isinstance(query, dict):
        return fail("query 必须是对象", code="validation")

    with get_conn(DB_PATH) as conn:
        row = create_night_report(
            conn,
            title=str(payload.get("title") or "").strip() or report["hero"].get("title") or "今晚报告",
            creator=_request_actor(payload),
            report=report,
            query=query or {},
            raw_answer=str(payload.get("raw_answer") or ""),
        )
    return ok({"report": row})


@app.get("/api/night-reports")
def api_night_reports_list():
    limit = int(request.args.get("limit") or 50)
    with get_conn(DB_PATH) as conn:
        rows = list_night_reports(conn, limit=limit)
    return ok({"reports": rows})


@app.get("/api/night-reports/<int:report_id>")
def api_night_reports_get(report_id: int):
    with get_conn(DB_PATH) as conn:
        row = get_night_report(conn, report_id)
    if not row:
        return fail("报告不存在或已删除", code="not_found", status=404)
    return ok({"report": row})


@app.post("/api/night-reports/<int:report_id>/share")
def api_night_reports_share(report_id: int):
    with get_conn(DB_PATH) as conn:
        token = create_night_report_share(conn, report_id)
    if not token:
        return fail("报告不存在或已删除", code="not_found", status=404)
    share_path = f"/night-report/share/{token}"
    return ok({"share_token": token, "share_path": share_path, "share_url": request.host_url.rstrip("/") + share_path})


@app.get("/api/night-reports/share/<share_token>")
def api_night_reports_share_get(share_token: str):
    with get_conn(DB_PATH) as conn:
        row = get_night_report_by_share_token(conn, share_token)
    if not row:
        return fail("分享不存在或已失效", code="not_found", status=404)
    return ok({"report": row})


@app.post("/api/night-reports/<int:report_id>/comments")
def api_night_report_comments_create(report_id: int):
    payload = request.get_json(silent=True) or {}
    body = " ".join(str(payload.get("body") or "").split()).strip()
    if not body:
        return fail("评论内容不能为空", code="validation")
    anchor_key = " ".join(str(payload.get("anchor_key") or "report").split()).strip() or "report"
    anchor_label = " ".join(str(payload.get("anchor_label") or "").split()).strip()

    with get_conn(DB_PATH) as conn:
        if not get_night_report(conn, report_id):
            return fail("报告不存在或已删除", code="not_found", status=404)
        comment = insert_night_report_comment(
            conn,
            report_id=report_id,
            actor=_request_actor(payload),
            anchor_key=anchor_key,
            anchor_label=anchor_label,
            body=body,
        )
    return ok({"comment": comment})


@app.post("/api/llm/chat")
def api_llm_chat():
    """
    LLM 多轮工具调用：服务端请求 OpenAI-compatible Chat Completions，工具通过 HTTP 访问本机统计 API。

    PowerShell curl 示例（见 backend/llm_chat.py 顶部注释的 JSON 转义说明）。

    Body: { "messages": [...], "time_range_override"?: { game_creation_from?, game_creation_to?, mode?, include_ephemeral? }, "debug"?: bool }
    """
    payload = request.get_json(silent=True) or {}
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return fail("messages 须为非空数组", code="validation")

    tro = payload.get("time_range_override")
    debug = bool(payload.get("debug"))
    raw_sys = payload.get("system_prompt")
    system_prompt = str(raw_sys).strip() if raw_sys else None

    try:
        out = run_llm_chat_turns(
            messages,
            time_range_override=tro if isinstance(tro, dict) else None,
            system_prompt=system_prompt,
            debug=debug,
            http_get=flask_test_client_getter(app),
        )
    except requests.HTTPError as e:
        logger.warning("LLM chat HTTPError: %s", e)
        return fail(f"上游 LLM 请求失败: {e}", code="llm_upstream", status=502)
    except LlmUpstreamError as e:
        logger.warning("LLM chat 网络错误: %s", e)
        return fail(str(e), code="llm_upstream", status=502)
    except Exception as e:
        logger.warning("LLM chat 失败: %s", e)
        return fail(str(e), code="llm", status=502)

    if not out.get("ok"):
        code = "llm_config" if "API_KEY" in str(out.get("error") or "") else "llm"
        st = 503 if code == "llm_config" else 500
        return jsonify(
            {
                "ok": False,
                "error": out.get("error"),
                "answer": out.get("answer", ""),
                "debug_rounds": out.get("debug_rounds"),
            }
        ), st

    body: dict[str, Any] = {
        "ok": True,
        "answer": out.get("answer", ""),
        "context_messages": out.get("context_messages"),
    }
    if debug and out.get("debug_rounds") is not None:
        body["debug_rounds"] = out["debug_rounds"]
    return jsonify(body)


_EXPORT_DETAIL_SQL = """
SELECT b.game_id AS lcu_game_id, b.game_creation, b.queue_id, b.game_mode, b.map_id,
       b.game_duration, b.platform_id,
       d.puuid, d.user_row_id, d.summoner_display, d.champion_id, d.champion_name,
       d.team_id, d.lane_cn, d.kills, d.deaths, d.assists, d.gold_earned, d.cs, d.win,
       d.vision_score, d.total_damage, d.total_player_score, d.total_score_rank,
       d.team_kills, d.kill_participation, d.is_mvp_approx, d.stats_json
FROM battle_detail d
JOIN battle b ON b.id = d.battle_id
WHERE COALESCE(b.ephemeral, 0) = 0
ORDER BY b.game_creation DESC, d.team_id, d.champion_id
"""


@app.get("/api/export/battle-details.csv")
def export_battle_details_csv():
    """导出全部已入库对局明细为 CSV（UTF-8 BOM，便于 Excel 打开）。"""

    def gen():
        yield "\ufeff"
        with get_conn(DB_PATH) as conn:
            cur = conn.execute(_EXPORT_DETAIL_SQL)
            header = [c[0] for c in cur.description]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(header)
            yield buf.getvalue()
            for row in cur:
                buf.seek(0)
                buf.truncate(0)
                w.writerow(list(row))
                yield buf.getvalue()

    return Response(
        gen(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="battle-details.csv"'},
    )


@app.get("/api/export/battle-details.json")
def export_battle_details_json():
    """导出同上数据为 JSON 数组（数据量大时占用内存）。"""
    with get_conn(DB_PATH) as conn:
        cur = conn.execute(_EXPORT_DETAIL_SQL)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    body = json.dumps(rows, ensure_ascii=False, indent=2)
    return Response(
        body,
        mimetype="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="battle-details.json"'},
    )


@app.route("/", defaults={"path": ""})
@app.get("/<path:path>")
def serve_frontend(path: str):
    """生产环境托管 frontend/dist（需先 npm run build）。开发时常用 Vite :5173，可不构建。"""
    if path.startswith("api"):
        return fail("Not found", code="not_found", status=404)
    if not FRONTEND_DIST.is_dir():
        return Response(
            "<!DOCTYPE html><meta charset=utf-8>"
            "<p>前端未构建。本地开发请开 Vite：<code>npm run dev</code>（默认 <code>http://127.0.0.1:5173</code>）。</p>"
            "<p>单机对外访问请先：<code>cd frontend && npm run build</code>，再用 <code>FLASK_HOST=0.0.0.0</code> 启动后端。</p>",
            mimetype="text/html; charset=utf-8",
            status=503,
        )
    root = FRONTEND_DIST
    if path:
        candidate = (root / path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return fail("Bad path", status=400)
        if candidate.is_file():
            return send_from_directory(root, path)
    return send_from_directory(root, "index.html")


if __name__ == "__main__":
    import os

    port = int(os.environ.get("FLASK_PORT", DEFAULT_PORT))
    host = (os.environ.get("FLASK_HOST") or "127.0.0.1").strip() or "127.0.0.1"
    debug = os.environ.get("FLASK_DEBUG", "true").lower() in ("1", "true", "yes")
    use_reloader = os.environ.get("FLASK_USE_RELOADER", "true").lower() in ("1", "true", "yes")
    reloader_parent = use_reloader and debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true"
    logger.info("Flask 监听 http://%s:%s （Windows 勿用 5000，易被系统占用）", host, port)
    if host == "0.0.0.0":
        logger.info("已向所有网卡开放；同步仍依赖本机 LCU，勿在无防护情况下把该端口暴露到公网。")
    if not reloader_parent:
        status = start_qq_bot_background(app, SETTINGS)
        if status.get("enabled"):
            logger.info(
                "QQ Bot 状态：configured=%s running=%s last_error=%s",
                status.get("configured"),
                status.get("running"),
                status.get("last_error") or "",
            )
    app.run(host=host, port=port, debug=debug, use_reloader=use_reloader and debug)
