# -*- coding: utf-8 -*-
"""
OpenAI-compatible tool definitions + HTTP execution against本仓库现有 REST。

工具只做 GET，映射到 app.py 中路由；参数名与 query string 一致。
时间范围：game_creation_from / game_creation_to（毫秒，与 battle.game_creation / LCU 一致）。
可选替代键：time_from / time_to（执行层会归一化）。

注意：/api/overview 当前实现不含时间筛选（仅 mode / include_ephemeral）。
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable
from urllib.parse import urlencode, urlparse

import requests

logger = logging.getLogger(__name__)

# 与 app.py 统计接口通用 query 一致
_SCOPE_QUERY = frozenset(
    {"mode", "include_ephemeral", "game_creation_from", "game_creation_to"}
)
_PATH_PLACEHOLDERS = ("game_id", "user_id")

_MODE_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": ["all", "sr_like", "aram_like", "arena_like", "other"],
    "description": (
        "玩法分桶，按用户问题选择并在每次统计类工具调用中显式传入："
        "sr_like=召唤师峡谷；aram_like=极地大乱斗/嚎哭深渊；"
        "arena_like=斗魂竞技场；all=全部玩法；other=其它。"
    ),
}

# --- OpenAI Chat Completions `tools` 列表 ---
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "stats_list_users",
            "description": "列出库内已绑定玩家（含 id、display_name、game_name、tag_line）。提问涉及「都有谁」「user_id」时优先调用。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_list_squads",
            "description": "列出保存的车队及成员 user_ids。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_lookup",
            "description": "用 Riot ID（gameName#tagLine）反查 user_id。参数可提供 riot_id，或 game_name + tag_line。",
            "parameters": {
                "type": "object",
                "properties": {
                    "riot_id": {"type": "string", "description": "例如 PlayerName#1234"},
                    "game_name": {"type": "string"},
                    "tag_line": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_overview",
            "description": "全局概览与 fun_extremes 摘要（不含时间筛选；仅 mode / include_ephemeral）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {**_MODE_PROPERTY, "description": "玩法分桶，默认 all（总览无时间筛选）"},
                    "include_ephemeral": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_rankings",
            "description": "绑定玩家排行榜：胜率/MVP/KDA/场均输出等。kind 见枚举。",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": [
                            "winrate",
                            "mvp",
                            "kda",
                            "avg_damage",
                            "avg_gold",
                            "avg_damage_taken",
                            "avg_kills",
                            "avg_deaths",
                            "avg_assists",
                        ],
                        "default": "winrate",
                    },
                    "limit": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_party",
            "description": "开黑队友组合统计（默认需同一局同队绑定玩家≥2）。min_games 为最少共同场次。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_games": {"type": "integer", "default": 5},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_war_criminal",
            "description": "趣味「战犯」排行（适合「谁最坑」「犯罪指数」类问题，口径见后端 fun_analysis）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_games": {"type": "integer", "default": 8},
                    "limit": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_carry_me",
            "description": "趣味「带我赢」排行：评估队友carry贡献。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_wins": {"type": "integer", "default": 5},
                    "limit": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_feed_index",
            "description": "趣味「送人头指数」排行；deaths_threshold 控制单场暴毙阈值。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_games": {"type": "integer", "default": 8},
                    "deaths_threshold": {"type": "integer", "default": 8},
                    "limit": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_lane_conflicts",
            "description": "同位置冲突等趣味统计。",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_streaks",
            "description": "给定多名 user_id（逗号分隔）的开黑连胜连败等。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_ids": {
                        "type": "string",
                        "description": "逗号分隔数字，例如 \"1,2,3\"",
                    },
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_duo_synergy",
            "description": "两名玩家的双排默契扩展统计（默认 mode=sr_like）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_a": {"type": "integer"},
                    "user_b": {"type": "integer"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_a", "user_b"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_duo_debt",
            "description": "两名玩家的「欠债」趣味指标。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_a": {"type": "integer"},
                    "user_b": {"type": "integer"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_a", "user_b"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_squad_stats",
            "description": "车队整体趣味统计；可提供 user_ids（逗号分隔）或 squad_id。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_ids": {"type": "string", "description": "逗号分隔 user id"},
                    "squad_id": {"type": "integer"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_summary",
            "description": "单个绑定玩家的个人统计汇总；riot_id 或 game_name+tag_line。",
            "parameters": {
                "type": "object",
                "properties": {
                    "riot_id": {"type": "string"},
                    "game_name": {"type": "string"},
                    "tag_line": {"type": "string"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_heroes",
            "description": "单个绑定玩家的英雄池战绩；min_games 过滤样本太少的英雄。",
            "parameters": {
                "type": "object",
                "properties": {
                    "riot_id": {"type": "string"},
                    "game_name": {"type": "string"},
                    "tag_line": {"type": "string"},
                    "min_games": {"type": "integer", "default": 3},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_trends",
            "description": "单个绑定玩家的滑动窗口胜率与连胜连败趋势。",
            "parameters": {
                "type": "object",
                "properties": {
                    "riot_id": {"type": "string"},
                    "game_name": {"type": "string"},
                    "tag_line": {"type": "string"},
                    "window": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_heroes_by_champion",
            "description": "指定 champion_id（整数），返回各绑定玩家在该英雄上的汇总（用于「谁船长玩得最好」需先解析船长 champion_id，可用 stats_champions_played 辅助）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "champion_id": {"type": "integer"},
                    "min_games": {"type": "integer", "default": 1},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["champion_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_champions_played",
            "description": "所有绑定玩家出现过的英雄列表及出场次数，用于查 champion_id 或热门英雄。",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_duo_same_team",
            "description": (
                "两名绑定玩家同队战绩（可按玩法/时间筛选）。"
                "champion_id：两人同队且其中至少一人玩该英雄（先 stats_champions_played 查 id）；"
                "champion_id_a 仅 A 玩、champion_id_b 仅 B 玩；返回 recent_games 逐局明细。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user_a": {"type": "integer"},
                    "user_b": {"type": "integer"},
                    "champion_id": {
                        "type": "integer",
                        "description": "两人同队且至少一人使用该 champion_id",
                    },
                    "champion_id_a": {"type": "integer", "description": "两人同队且 user_a 使用该英雄"},
                    "champion_id_b": {"type": "integer", "description": "两人同队且 user_b 使用该英雄"},
                    "recent_limit": {"type": "integer", "default": 15},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_a", "user_b"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_battles_rich",
            "description": "分页战绩卡片（含参与者）；可看最近对局摘要。",
            "parameters": {
                "type": "object",
                "properties": {
                    "page": {"type": "integer", "default": 1},
                    "limit": {"type": "integer", "default": 10},
                    "focus_user_id": {"type": "integer"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_battles",
            "description": "分页对局列表（battle 摘要，无参与者明细）；比 rich 更轻量。",
            "parameters": {
                "type": "object",
                "properties": {
                    "page": {"type": "integer", "default": 1},
                    "limit": {"type": "integer", "default": 30},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_rankings_metric_boxplots",
            "description": "队内各玩家单场指标箱线图（伤害/经济/KDA 等分布），与排行榜同口径。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_games": {"type": "integer", "default": 3},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_lane_performance",
            "description": "仅召唤师峡谷：各绑定玩家在哪条分路胜率更高。问大乱斗时不要调用本工具。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_games_per_lane": {"type": "integer", "default": 3},
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_stats_by_id",
            "description": "按数字 user_id 查个人统计汇总（已知 id 时用，比 riot_id 路径更直接）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer"},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_trends_by_id",
            "description": "按 user_id 查滑动窗口胜率与连胜连败趋势。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer"},
                    "window": {"type": "integer", "default": 20},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_user_heroes_by_id",
            "description": "按 user_id 查英雄池战绩。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer"},
                    "min_games": {"type": "integer", "default": 3},
                    "mode": _MODE_PROPERTY,
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_daily_omen",
            "description": "趣味「今日玄学签」：基于该玩家近期战绩生成签文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {"type": "integer"},
                    "recent": {"type": "integer", "default": 24, "description": "参考最近 N 场"},
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "required": ["user_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_highlights",
            "description": "名场面：手动标记 + 自动多杀扫描（merge=1 时合并）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "merge": {"type": "boolean", "default": True},
                    "limit": {"type": "integer", "default": 40},
                    "include_ephemeral": {"type": "boolean"},
                    "game_creation_from": {"type": "integer"},
                    "game_creation_to": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_fun_comeback_status",
            "description": "翻盘识别功能当前状态说明（占位/是否可用）。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats_game_details",
            "description": "单场对局详情（LCU game_id）。",
            "parameters": {
                "type": "object",
                "properties": {"game_id": {"type": "integer"}},
                "required": ["game_id"],
                "additionalProperties": False,
            },
        },
    },
]

# name -> (path, allowed_query_keys)
_TOOL_ROUTES: dict[str, tuple[str, frozenset[str]]] = {
    "stats_list_users": ("/api/users", frozenset()),
    "stats_list_squads": ("/api/squads", frozenset()),
    "stats_user_lookup": (
        "/api/users/lookup",
        frozenset({"riot_id", "game_name", "tag_line"}),
    ),
    "stats_overview": ("/api/overview", frozenset({"mode", "include_ephemeral"})),
    "stats_rankings": (
        "/api/rankings",
        frozenset(
            {
                "kind",
                "limit",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_party": (
        "/api/party-stats",
        frozenset(
            {"min_games", "mode", "include_ephemeral", "game_creation_from", "game_creation_to"}
        ),
    ),
    "stats_fun_war_criminal": (
        "/api/fun/war-criminal-ranking",
        frozenset(
            {
                "min_games",
                "limit",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_fun_carry_me": (
        "/api/fun/carry-me-ranking",
        frozenset(
            {
                "min_wins",
                "limit",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_fun_feed_index": (
        "/api/fun/feed-index",
        frozenset(
            {
                "min_games",
                "deaths_threshold",
                "limit",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_fun_lane_conflicts": (
        "/api/fun/lane-conflicts",
        frozenset({"mode", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_fun_streaks": (
        "/api/fun/streaks",
        frozenset({"user_ids", "mode", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_fun_duo_synergy": (
        "/api/fun/duo-synergy",
        frozenset(
            {"user_a", "user_b", "mode", "include_ephemeral", "game_creation_from", "game_creation_to"}
        ),
    ),
    "stats_fun_duo_debt": (
        "/api/fun/duo-debt",
        frozenset({"user_a", "user_b", "mode", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_fun_squad_stats": (
        "/api/fun/squad-stats",
        frozenset(
            {
                "user_ids",
                "squad_id",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_user_summary": (
        "/api/users/stats",
        frozenset(
            {
                "riot_id",
                "game_name",
                "tag_line",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_user_heroes": (
        "/api/users/heroes",
        frozenset(
            {
                "riot_id",
                "game_name",
                "tag_line",
                "min_games",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_user_trends": (
        "/api/users/trends",
        frozenset(
            {
                "riot_id",
                "game_name",
                "tag_line",
                "window",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_heroes_by_champion": (
        "/api/heroes/by-champion",
        frozenset(
            {
                "champion_id",
                "min_games",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_champions_played": (
        "/api/meta/champions-played",
        frozenset({"mode", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_duo_same_team": (
        "/api/stats/duo",
        frozenset(
            {
                "user_a",
                "user_b",
                "champion_id",
                "champion_id_a",
                "champion_id_b",
                "recent_limit",
                "mode",
                "include_ephemeral",
                "game_creation_from",
                "game_creation_to",
            }
        ),
    ),
    "stats_battles_rich": (
        "/api/battles/rich",
        frozenset({"page", "limit", "focus_user_id"} | _SCOPE_QUERY),
    ),
    "stats_battles": (
        "/api/battles",
        frozenset({"page", "limit"} | _SCOPE_QUERY),
    ),
    "stats_rankings_metric_boxplots": (
        "/api/rankings/metric-boxplots",
        frozenset({"min_games"} | _SCOPE_QUERY),
    ),
    "stats_lane_performance": (
        "/api/lane-performance",
        frozenset({"min_games_per_lane", "min_games", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_user_stats_by_id": ("/api/users/{user_id}/stats", _SCOPE_QUERY),
    "stats_user_trends_by_id": (
        "/api/users/{user_id}/trends",
        frozenset({"window"} | _SCOPE_QUERY),
    ),
    "stats_user_heroes_by_id": (
        "/api/users/{user_id}/heroes",
        frozenset({"min_games"} | _SCOPE_QUERY),
    ),
    "stats_fun_daily_omen": (
        "/api/fun/daily-omen",
        frozenset({"user_id", "recent", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_fun_highlights": (
        "/api/fun/highlights",
        frozenset({"merge", "limit", "include_ephemeral", "game_creation_from", "game_creation_to"}),
    ),
    "stats_fun_comeback_status": ("/api/fun/comeback-status", frozenset()),
    "stats_game_details": ("/api/games/{game_id}/details", frozenset()),
}


def _normalize_time_keys(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(raw)
    if "time_from" in out and "game_creation_from" not in out:
        out["game_creation_from"] = out.pop("time_from")
    if "time_to" in out and "game_creation_to" not in out:
        out["game_creation_to"] = out.pop("time_to")
    return out


def merge_scope(arguments: dict[str, Any], scope: dict[str, Any] | None) -> dict[str, Any]:
    """
    合并会话级 scope（时间、是否含缓存局等）与工具参数。
    mode：工具调用里显式传入的优先，便于模型按问题自选峡谷/大乱斗等；scope 不强制覆盖 mode。
    其它键：scope 覆盖 arguments（与会话时间筛选一致）。
    """
    base = _normalize_time_keys(dict(arguments))
    if not scope:
        return base
    merged = {**base}
    for k, v in _normalize_time_keys(dict(scope)).items():
        if v is None:
            continue
        if k == "mode" and str(base.get("mode") or "").strip():
            continue
        merged[k] = v
    return merged


def _serialize_query_value(v: Any) -> str | int | float | bool:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, str)):
        return v
    return str(v)


def _build_query(params: dict[str, Any], allowed: frozenset[str]) -> dict[str, Any]:
    q: dict[str, Any] = {}
    for k in allowed:
        if k not in params:
            continue
        v = params[k]
        if v is None or v == "":
            continue
        q[k] = _serialize_query_value(v)
    return q


def execute_tool_http(
    name: str,
    arguments: dict[str, Any],
    *,
    internal_base: str,
    scope: dict[str, Any] | None,
    timeout_sec: float = 90.0,
    max_chars: int = 120_000,
    http_get: Callable[[str], tuple[int, str]] | None = None,
) -> str:
    if name not in _TOOL_ROUTES:
        return json.dumps({"ok": False, "error": f"未知工具: {name}"}, ensure_ascii=False)

    path_tpl, allowed = _TOOL_ROUTES[name]
    merged = merge_scope(arguments, scope)

    path = path_tpl
    for ph_key in _PATH_PLACEHOLDERS:
        token = f"{{{ph_key}}}"
        if token not in path:
            continue
        val = merged.get(ph_key)
        if val is None:
            return json.dumps({"ok": False, "error": f"缺少 {ph_key}"}, ensure_ascii=False)
        path = path.replace(token, str(int(val)))

    base = internal_base.rstrip("/")
    qdict = _build_query(merged, allowed)
    url = f"{base}{path}"
    if qdict:
        url = f"{url}?{urlencode(qdict, doseq=True)}"

    try:
        if http_get is not None:
            status, text = http_get(url)
        else:
            r = requests.get(url, timeout=timeout_sec)
            status, text = r.status_code, r.text
        if len(text) > max_chars:
            text = text[:max_chars] + "\n…(truncated)…"
        if status >= 400:
            logger.warning("tool HTTP %s %s -> %s", name, url, status)
        return text
    except requests.RequestException as e:
        logger.warning("tool HTTP 失败 %s: %s", name, e)
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
    except Exception as e:
        logger.warning("tool 执行异常 %s: %s", name, e)
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


def flask_test_client_getter(app: Any) -> Callable[[str], tuple[int, str]]:
    """避免 dev server 单线程时对本进程 HTTP 自调用死锁：走 Werkzeug test_client。"""

    client = app.test_client()

    def _get(full_url: str) -> tuple[int, str]:
        parts = urlparse(full_url)
        path_q = parts.path or "/"
        if parts.query:
            path_q = f"{path_q}?{parts.query}"
        resp = client.get(path_q)
        return resp.status_code, resp.get_data(as_text=True)

    return _get


def tool_specs_json() -> str:
    """便于调试导出。"""
    return json.dumps(TOOL_DEFINITIONS, ensure_ascii=False, indent=2)
