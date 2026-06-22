# -*- coding: utf-8 -*-
"""SQLite 初始化与通用 CRUD（三张核心表）。"""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from game_modes import normalize_mode_arg, sql_mode_bucket_predicate


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    display_name TEXT NOT NULL,
    game_name TEXT,
    tag_line TEXT,
    summoner_name TEXT,
    region TEXT,
    puuid TEXT NOT NULL UNIQUE,
    summoner_id INTEGER,
    favorite_lane TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS person (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    display_name TEXT NOT NULL UNIQUE,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS battle (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL UNIQUE,
    game_creation INTEGER NOT NULL,
    queue_id INTEGER,
    game_mode TEXT,
    map_id INTEGER,
    game_duration INTEGER,
    platform_id TEXT,
    ephemeral INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_battle_creation ON battle(game_creation DESC);

CREATE TABLE IF NOT EXISTS battle_detail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    battle_id INTEGER NOT NULL,
    user_row_id INTEGER,
    puuid TEXT NOT NULL,
    summoner_display TEXT,
    champion_id INTEGER NOT NULL,
    champion_name TEXT,
    team_id INTEGER NOT NULL,
    lane_cn TEXT,
    kills INTEGER DEFAULT 0,
    deaths INTEGER DEFAULT 0,
    assists INTEGER DEFAULT 0,
    gold_earned INTEGER DEFAULT 0,
    cs INTEGER DEFAULT 0,
    win INTEGER NOT NULL DEFAULT 0,
    vision_score INTEGER DEFAULT 0,
    total_damage INTEGER DEFAULT 0,
    total_player_score REAL,
    total_score_rank INTEGER,
    team_kills INTEGER DEFAULT 0,
    kill_participation REAL,
    is_mvp_approx INTEGER DEFAULT 0,
    stats_json TEXT,
    FOREIGN KEY (battle_id) REFERENCES battle(id) ON DELETE CASCADE,
    FOREIGN KEY (user_row_id) REFERENCES user(id),
    UNIQUE(battle_id, puuid)
);

CREATE INDEX IF NOT EXISTS idx_detail_user ON battle_detail(user_row_id);
CREATE INDEX IF NOT EXISTS idx_detail_battle ON battle_detail(battle_id);

CREATE TABLE IF NOT EXISTS squad (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS squad_member (
    squad_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (squad_id, user_id),
    FOREIGN KEY (squad_id) REFERENCES squad(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES user(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS highlight (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    battle_id INTEGER NOT NULL,
    user_row_id INTEGER,
    tag TEXT NOT NULL,
    note TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (battle_id) REFERENCES battle(id) ON DELETE CASCADE,
    FOREIGN KEY (user_row_id) REFERENCES user(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_highlight_battle ON highlight(battle_id);
"""


def ensure_battle_detail_schema(conn: sqlite3.Connection) -> None:
    """旧库补列：participants[].stats 全量 JSON。"""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(battle_detail)").fetchall()}
    if "stats_json" not in cols:
        conn.execute("ALTER TABLE battle_detail ADD COLUMN stats_json TEXT")


def ensure_user_schema(conn: sqlite3.Connection) -> None:
    """旧库补列：SGP 战绩区服、真实使用者归属。"""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(user)").fetchall()}
    if "sgp_server_id" not in cols:
        conn.execute("ALTER TABLE user ADD COLUMN sgp_server_id TEXT")
    if "person_id" not in cols:
        conn.execute("ALTER TABLE user ADD COLUMN person_id INTEGER")


def ensure_person_schema(conn: sqlite3.Connection) -> None:
    """真实使用者表；旧数据按 user.display_name 自动各自归属。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS person (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT NOT NULL UNIQUE,
            created_at TEXT DEFAULT (datetime('now'))
        )
        """
    )
    ensure_user_schema(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_user_person ON user(person_id)")
    rows = conn.execute(
        """
        SELECT id, display_name
        FROM user
        WHERE person_id IS NULL
           OR person_id NOT IN (SELECT id FROM person)
        ORDER BY id
        """
    ).fetchall()
    for row in rows:
        user_id = int(row[0])
        name = _clean_person_name(row[1]) or f"玩家{user_id}"
        person_id = ensure_person(conn, name)
        conn.execute(
            "UPDATE user SET person_id = ?, display_name = ? WHERE id = ?",
            (person_id, name, user_id),
        )


def _clean_person_name(display_name: str | None) -> str:
    return " ".join(str(display_name or "").split()).strip()[:80]


def ensure_person(conn: sqlite3.Connection, display_name: str) -> int:
    name = _clean_person_name(display_name)
    if not name:
        raise ValueError("display_name is required")
    conn.execute("INSERT OR IGNORE INTO person(display_name) VALUES (?)", (name,))
    row = conn.execute("SELECT id FROM person WHERE display_name = ?", (name,)).fetchone()
    return int(row[0])


def ensure_battle_ephemeral_schema(conn: sqlite3.Connection) -> None:
    """旧库补列：会话缓存局（关闭后端时删除，不参与统计）。"""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(battle)").fetchall()}
    if "ephemeral" not in cols:
        conn.execute("ALTER TABLE battle ADD COLUMN ephemeral INTEGER NOT NULL DEFAULT 0")


def apply_sqlite_pragmas(conn: sqlite3.Connection) -> None:
    """WAL + 忙等：同步写库时允许统计页等只读查询并发。"""
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 60000")


def init_db(db_path: Path) -> None:
    """创建数据文件与表结构。"""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path, timeout=60.0) as conn:
        apply_sqlite_pragmas(conn)
        conn.executescript(SCHEMA)
        ensure_battle_detail_schema(conn)
        ensure_user_schema(conn)
        ensure_person_schema(conn)
        ensure_battle_ephemeral_schema(conn)
        ensure_fun_tables(conn)
        ensure_activity_log_table(conn)
        ensure_llm_share_table(conn)
        ensure_night_report_tables(conn)
        conn.commit()


@contextmanager
def get_conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.row_factory = sqlite3.Row
    apply_sqlite_pragmas(conn)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def insert_user(
    conn: sqlite3.Connection,
    *,
    display_name: str,
    puuid: str,
    game_name: str | None = None,
    tag_line: str | None = None,
    summoner_name: str | None = None,
    region: str | None = None,
    summoner_id: int | None = None,
    favorite_lane: str | None = None,
    sgp_server_id: str | None = None,
) -> int:
    ensure_user_schema(conn)
    ensure_person_schema(conn)
    clean_name = _clean_person_name(display_name)
    person_id = ensure_person(conn, clean_name)
    conn.execute(
        """
        INSERT INTO user (
            display_name, game_name, tag_line, summoner_name, region, puuid, summoner_id, favorite_lane, sgp_server_id, person_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(puuid) DO UPDATE SET
            display_name=excluded.display_name,
            person_id=excluded.person_id,
            game_name=excluded.game_name,
            tag_line=excluded.tag_line,
            summoner_name=excluded.summoner_name,
            region=excluded.region,
            summoner_id=excluded.summoner_id,
            favorite_lane=excluded.favorite_lane,
            sgp_server_id=COALESCE(excluded.sgp_server_id, user.sgp_server_id)
        """,
        (
            clean_name,
            game_name,
            tag_line,
            summoner_name,
            region,
            puuid,
            summoner_id,
            favorite_lane,
            sgp_server_id,
            person_id,
        ),
    )
    row = conn.execute("SELECT id FROM user WHERE puuid = ?", (puuid,)).fetchone()
    uid = int(row[0])
    backfill_battle_detail_user_row_ids(conn)
    return uid


def backfill_battle_detail_user_row_ids(conn: sqlite3.Connection) -> int:
    """
    按 puuid 写入 battle_detail.user_row_id。
    解决：先同步的对局里已有两人明细，但晚绑定的那个人曾为 NULL，统计用 user_row_id 会漏局。
    """
    cur = conn.execute(
        """
        UPDATE battle_detail
        SET user_row_id = (
            SELECT u.id FROM user u WHERE u.puuid = battle_detail.puuid LIMIT 1
        )
        WHERE EXISTS (SELECT 1 FROM user u WHERE u.puuid = battle_detail.puuid)
        """
    )
    return int(cur.rowcount or 0)


def list_users(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ensure_person_schema(conn)
    cur = conn.execute(
        """
        SELECT u.*, p.display_name AS person_name
        FROM user u
        LEFT JOIN person p ON p.id = u.person_id
        ORDER BY u.id
        """
    )
    return [dict(r) for r in cur.fetchall()]


def get_user_sgp_server_id(conn: sqlite3.Connection, puuid: str) -> str | None:
    """若该行配置了独立 SGP 区服（腾讯 TENCENT_*），同步战绩时使用。"""
    ensure_user_schema(conn)
    cur = conn.execute("SELECT sgp_server_id FROM user WHERE puuid = ?", (puuid,))
    r = cur.fetchone()
    if not r or r[0] is None:
        return None
    s = str(r[0]).strip().upper()
    return s or None


def get_user(conn: sqlite3.Connection, user_id: int) -> dict[str, Any] | None:
    ensure_person_schema(conn)
    cur = conn.execute(
        """
        SELECT u.*, p.display_name AS person_name
        FROM user u
        LEFT JOIN person p ON p.id = u.person_id
        WHERE u.id = ?
        """,
        (user_id,),
    )
    r = cur.fetchone()
    return dict(r) if r else None


def update_user_display_name(conn: sqlite3.Connection, user_id: int, display_name: str) -> dict[str, Any] | None:
    ensure_person_schema(conn)
    name = _clean_person_name(display_name)
    if not name:
        return None
    person_id = ensure_person(conn, name)
    conn.execute(
        "UPDATE user SET display_name = ?, person_id = ? WHERE id = ?",
        (name, person_id, int(user_id)),
    )
    return get_user(conn, int(user_id))


def get_user_by_game_tag(conn: sqlite3.Connection, game_name: str, tag_line: str) -> dict[str, Any] | None:
    """
    玩家可见的 Riot ID：gameName + tagLine（客户端展示为 游戏名#标签）。
    与入库字段 user.game_name / user.tag_line 对应（trim 后比对；再做一遍 lower 兼容大小写）。
    """
    gn = (game_name or "").strip()
    tl = (tag_line or "").strip()
    if not gn or not tl:
        return None
    cur = conn.execute(
        """
        SELECT * FROM user
        WHERE TRIM(COALESCE(game_name, '')) = ?
          AND TRIM(COALESCE(tag_line, '')) = ?
        LIMIT 1
        """,
        (gn, tl),
    )
    r = cur.fetchone()
    if r:
        return dict(r)
    cur = conn.execute(
        """
        SELECT * FROM user
        WHERE lower(TRIM(COALESCE(game_name, ''))) = lower(?)
          AND lower(TRIM(COALESCE(tag_line, ''))) = lower(?)
        LIMIT 1
        """,
        (gn, tl),
    )
    r = cur.fetchone()
    return dict(r) if r else None


def get_all_puuids(conn: sqlite3.Connection) -> set[str]:
    cur = conn.execute("SELECT puuid FROM user")
    return {r[0] for r in cur.fetchall()}


def insert_battle_ignore(conn: sqlite3.Connection, battle_row: dict[str, Any]) -> int | None:
    """插入 battle，若 game_id 冲突则返回已有 id。"""
    row = {**battle_row, "ephemeral": int(battle_row.get("ephemeral", 0))}
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO battle (
            game_id, game_creation, queue_id, game_mode, map_id, game_duration, platform_id, ephemeral
        )
        VALUES (:game_id, :game_creation, :queue_id, :game_mode, :map_id, :game_duration, :platform_id, :ephemeral)
        """,
        row,
    )
    if cur.rowcount:
        return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
    r = conn.execute("SELECT id FROM battle WHERE game_id = ?", (row["game_id"],)).fetchone()
    return int(r[0]) if r else None


def promote_battle_persistent(conn: sqlite3.Connection, game_id: int) -> None:
    """同步命中该局时降为永久入库（覆盖此前的会话缓存标记）。"""
    conn.execute(
        "UPDATE battle SET ephemeral = 0 WHERE game_id = ?",
        (int(game_id),),
    )


def delete_ephemeral_battles(conn: sqlite3.Connection) -> int:
    """删除所有 ephemeral=1 的对局及其 battle_detail（级联）。"""
    cur = conn.execute("DELETE FROM battle WHERE COALESCE(ephemeral, 0) = 1")
    return int(cur.rowcount or 0)


def count_ephemeral_battles(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute("SELECT COUNT(*) FROM battle WHERE COALESCE(ephemeral, 0) = 1").fetchone()[0]
    )


def insert_battle_details_batch(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> None:
    """批量写入详情，冲突则忽略（去重）。"""
    if not rows:
        return
    conn.executemany(
        """
        INSERT OR IGNORE INTO battle_detail (
            battle_id, user_row_id, puuid, summoner_display, champion_id, champion_name,
            team_id, lane_cn, kills, deaths, assists, gold_earned, cs, win,
            vision_score, total_damage, total_player_score, total_score_rank,
            team_kills, kill_participation, is_mvp_approx, stats_json
        ) VALUES (
            :battle_id, :user_row_id, :puuid, :summoner_display, :champion_id, :champion_name,
            :team_id, :lane_cn, :kills, :deaths, :assists, :gold_earned, :cs, :win,
            :vision_score, :total_damage, :total_player_score, :total_score_rank,
            :team_kills, :kill_participation, :is_mvp_approx, :stats_json
        )
        """,
        rows,
    )


def get_battle_by_game_id(conn: sqlite3.Connection, game_id: int) -> dict[str, Any] | None:
    """按 LCU 对局 id（game_id）查 battle 行。"""
    cur = conn.execute("SELECT * FROM battle WHERE game_id = ?", (game_id,))
    r = cur.fetchone()
    return dict(r) if r else None


def list_battle_details(conn: sqlite3.Connection, battle_internal_id: int) -> list[dict[str, Any]]:
    """一局内全部参战者明细（入库时的抽取字段）。"""
    cur = conn.execute(
        """
        SELECT * FROM battle_detail
        WHERE battle_id = ?
        ORDER BY team_id, champion_id
        """,
        (battle_internal_id,),
    )
    return [dict(r) for r in cur.fetchall()]


def _battle_list_where_sql(
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> tuple[str, list[Any]]:
    """生成 `` WHERE ...`` 片段（无匹配条件时返回空串）及绑定参数。"""
    mode_bucket = normalize_mode_arg(mode_bucket)
    clauses: list[str] = []
    params: list[Any] = []
    if not include_ephemeral:
        clauses.append("COALESCE(ephemeral, 0) = 0")
    mode_pred = sql_mode_bucket_predicate(mode_bucket)
    if mode_pred:
        clauses.append(mode_pred)
    if game_creation_from is not None:
        clauses.append("game_creation >= ?")
        params.append(int(game_creation_from))
    if game_creation_to is not None:
        clauses.append("game_creation <= ?")
        params.append(int(game_creation_to))
    if not clauses:
        return "", []
    return " WHERE " + " AND ".join(clauses), params


def query_battles_page(
    conn: sqlite3.Connection,
    limit: int = 50,
    offset: int = 0,
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> list[dict[str, Any]]:
    where_sql, params = _battle_list_where_sql(
        mode_bucket=mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    cur = conn.execute(
        f"""
        SELECT * FROM battle{where_sql} ORDER BY game_creation DESC LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    )
    return [dict(r) for r in cur.fetchall()]


def query_battles_rich_page(
    conn: sqlite3.Connection,
    limit: int = 25,
    offset: int = 0,
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> list[dict[str, Any]]:
    """
    分页 battle + 本页全部 battle_detail（按 battle_id 分组）。
    每项: {"battle": row, "participants": [detail, ...]}，顺序与游戏时间倒序一致。
    """
    battles_list = query_battles_page(
        conn,
        limit=limit,
        offset=offset,
        mode_bucket=mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    if not battles_list:
        return []
    ids = [int(b["id"]) for b in battles_list]
    placeholders = ",".join("?" * len(ids))
    cur = conn.execute(
        f"""
        SELECT * FROM battle_detail
        WHERE battle_id IN ({placeholders})
        ORDER BY battle_id, team_id, champion_id
        """,
        ids,
    )
    by_battle: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in cur.fetchall():
        row = dict(r)
        by_battle[int(row["battle_id"])].append(row)
    out: list[dict[str, Any]] = []
    for b in battles_list:
        bid = int(b["id"])
        out.append({"battle": b, "participants": by_battle.get(bid, [])})
    return out


def count_battles(
    conn: sqlite3.Connection,
    *,
    mode_bucket: str = "all",
    include_ephemeral: bool = False,
    game_creation_from: int | None = None,
    game_creation_to: int | None = None,
) -> int:
    where_sql, params = _battle_list_where_sql(
        mode_bucket=mode_bucket,
        include_ephemeral=include_ephemeral,
        game_creation_from=game_creation_from,
        game_creation_to=game_creation_to,
    )
    row = conn.execute(f"SELECT COUNT(*) FROM battle{where_sql}", params).fetchone()
    return int(row[0])


def load_champions_zh_cn_from_disk(db_path: Path) -> dict[int, str]:
    """读取 database/champions_zh_CN.json（与入库用英雄表同级目录）。"""
    p = db_path.parent / "champions_zh_CN.json"
    if not p.is_file():
        return {}
    with open(p, encoding="utf-8") as f:
        raw = json.load(f)
    return {int(k): str(v) for k, v in raw.items()}


def backfill_battle_detail_champion_names(conn: sqlite3.Connection, id_to_name: dict[int, str]) -> int:
    """
    按 champion_id 将 battle_detail.champion_name 更新为 id_to_name 中的标准中文名。
    仅更新当前名称不一致的行；返回变更行数。
    """
    total = 0
    for cid, zh in id_to_name.items():
        cur = conn.execute(
            """
            UPDATE battle_detail
            SET champion_name = ?
            WHERE champion_id = ?
              AND IFNULL(champion_name, '') != ?
            """,
            (zh, cid, zh),
        )
        total += cur.rowcount
    return total


def delete_all_data(conn: sqlite3.Connection) -> None:
    """清空战绩（保留用户表可单独扩展；此处删除 battle 级联 detail）。"""
    conn.execute("DELETE FROM battle_detail")
    conn.execute("DELETE FROM battle")


def ensure_fun_tables(conn: sqlite3.Connection) -> None:
    """旧库补建 squad / highlight（若 INIT 已执行可无操作）。"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS squad (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS squad_member (
            squad_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (squad_id, user_id),
            FOREIGN KEY (squad_id) REFERENCES squad(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES user(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS highlight (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            battle_id INTEGER NOT NULL,
            user_row_id INTEGER,
            tag TEXT NOT NULL,
            note TEXT,
            source TEXT NOT NULL DEFAULT 'manual',
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (battle_id) REFERENCES battle(id) ON DELETE CASCADE,
            FOREIGN KEY (user_row_id) REFERENCES user(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_highlight_battle ON highlight(battle_id);
        """
    )


def list_squads(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ensure_fun_tables(conn)
    squads = conn.execute("SELECT * FROM squad ORDER BY id").fetchall()
    out: list[dict[str, Any]] = []
    for s in squads:
        sid = int(s["id"])
        mem = conn.execute(
            "SELECT user_id FROM squad_member WHERE squad_id = ? ORDER BY user_id",
            (sid,),
        ).fetchall()
        out.append(
            {
                "id": sid,
                "name": s["name"],
                "created_at": s["created_at"],
                "user_ids": [int(r["user_id"]) for r in mem],
            }
        )
    return out


def create_squad(conn: sqlite3.Connection, name: str, user_ids: list[int]) -> int:
    ensure_fun_tables(conn)
    cur = conn.execute("INSERT INTO squad (name) VALUES (?)", (name.strip() or "车队",))
    sid = int(cur.lastrowid)
    for uid in sorted(set(int(x) for x in user_ids if int(x) > 0)):
        conn.execute(
            "INSERT OR IGNORE INTO squad_member (squad_id, user_id) VALUES (?, ?)",
            (sid, uid),
        )
    return sid


def delete_squad(conn: sqlite3.Connection, squad_id: int) -> bool:
    ensure_fun_tables(conn)
    cur = conn.execute("DELETE FROM squad WHERE id = ?", (int(squad_id),))
    return int(cur.rowcount or 0) > 0


def insert_highlight(
    conn: sqlite3.Connection,
    *,
    battle_id: int,
    tag: str,
    note: str | None = None,
    user_row_id: int | None = None,
    source: str = "manual",
) -> int:
    ensure_fun_tables(conn)
    cur = conn.execute(
        """
        INSERT INTO highlight (battle_id, user_row_id, tag, note, source)
        VALUES (?, ?, ?, ?, ?)
        """,
        (int(battle_id), user_row_id, tag.strip(), (note or "").strip() or None, source),
    )
    return int(cur.lastrowid)


def delete_highlight(conn: sqlite3.Connection, highlight_id: int) -> bool:
    ensure_fun_tables(conn)
    cur = conn.execute("DELETE FROM highlight WHERE id = ?", (int(highlight_id),))
    return int(cur.rowcount or 0) > 0


def list_highlights(
    conn: sqlite3.Connection, *, limit: int = 50
) -> list[dict[str, Any]]:
    ensure_fun_tables(conn)
    limit = max(1, min(int(limit), 200))
    rows = conn.execute(
        """
        SELECT h.id, h.battle_id, h.user_row_id, h.tag, h.note, h.source, h.created_at,
               b.game_id, b.game_creation
        FROM highlight h
        JOIN battle b ON b.id = h.battle_id
        ORDER BY h.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def ensure_activity_log_table(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT,
            status_code INTEGER,
            detail_json TEXT,
            ip TEXT,
            user_agent TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_activity_log_id ON activity_log(id DESC);
        CREATE INDEX IF NOT EXISTS idx_activity_log_actor ON activity_log(actor);
        """
    )


def _activity_text(value: Any, default: str, limit: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        text = default
    return text[:limit]


def insert_activity_log(
    conn: sqlite3.Connection,
    *,
    actor: str | None,
    action: str,
    target: str | None = None,
    status_code: int | None = None,
    detail: Any = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> int:
    ensure_activity_log_table(conn)
    detail_json = None
    if detail is not None:
        detail_json = json.dumps(detail, ensure_ascii=False, sort_keys=True)
    cur = conn.execute(
        """
        INSERT INTO activity_log (
            actor, action, target, status_code, detail_json, ip, user_agent
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _activity_text(actor, "anonymous", 80),
            _activity_text(action, "event", 120),
            _activity_text(target, "", 240) or None,
            int(status_code) if status_code is not None else None,
            detail_json,
            _activity_text(ip, "", 80) or None,
            _activity_text(user_agent, "", 240) or None,
        ),
    )
    return int(cur.lastrowid)


def list_activity_logs(conn: sqlite3.Connection, *, limit: int = 100) -> list[dict[str, Any]]:
    ensure_activity_log_table(conn)
    limit = max(1, min(int(limit), 500))
    rows = conn.execute(
        """
        SELECT id, actor, action, target, status_code, detail_json, ip, user_agent, created_at
        FROM activity_log
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw = item.pop("detail_json", None)
        if raw:
            try:
                item["detail"] = json.loads(raw)
            except json.JSONDecodeError:
                item["detail"] = raw
        else:
            item["detail"] = None
        out.append(item)
    return out


def ensure_llm_share_table(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS llm_share (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            share_token TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_llm_share_token ON llm_share(share_token);
        """
    )


def create_llm_share(
    conn: sqlite3.Connection,
    *,
    title: str,
    messages: list[dict[str, str]],
    meta: dict[str, Any] | None = None,
) -> str:
    ensure_llm_share_table(conn)
    token = secrets.token_urlsafe(12)
    payload = json.dumps(
        {"messages": messages, "meta": meta or {}},
        ensure_ascii=False,
    )
    conn.execute(
        "INSERT INTO llm_share (share_token, title, payload_json) VALUES (?, ?, ?)",
        (token, title.strip() or "AI 分析", payload),
    )
    return token


def get_llm_share(conn: sqlite3.Connection, share_token: str) -> dict[str, Any] | None:
    ensure_llm_share_table(conn)
    row = conn.execute(
        "SELECT share_token, title, payload_json, created_at FROM llm_share WHERE share_token = ?",
        (share_token.strip(),),
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {
        "share_token": row["share_token"],
        "title": row["title"],
        "created_at": row["created_at"],
        "messages": payload.get("messages") or [],
        "meta": payload.get("meta") or {},
    }


def ensure_night_report_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS night_report (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            creator TEXT NOT NULL,
            query_json TEXT,
            report_json TEXT NOT NULL,
            raw_answer TEXT,
            share_token TEXT UNIQUE,
            shared_at TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_night_report_id ON night_report(id DESC);
        CREATE INDEX IF NOT EXISTS idx_night_report_created ON night_report(created_at DESC);

        CREATE TABLE IF NOT EXISTS night_report_comment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            actor TEXT NOT NULL,
            anchor_key TEXT NOT NULL,
            anchor_label TEXT,
            body TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (report_id) REFERENCES night_report(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_night_report_comment_report ON night_report_comment(report_id, id);
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(night_report)").fetchall()}
    if "share_token" not in cols:
        conn.execute("ALTER TABLE night_report ADD COLUMN share_token TEXT")
    if "shared_at" not in cols:
        conn.execute("ALTER TABLE night_report ADD COLUMN shared_at TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_night_report_share_token ON night_report(share_token)")


def _night_report_text(value: Any, default: str, limit: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        text = default
    return text[:limit]


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_load_obj(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _night_report_comments(conn: sqlite3.Connection, report_id: int) -> list[dict[str, Any]]:
    ensure_night_report_tables(conn)
    rows = conn.execute(
        """
        SELECT id, report_id, actor, anchor_key, anchor_label, body, created_at
        FROM night_report_comment
        WHERE report_id = ?
        ORDER BY id
        """,
        (int(report_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def create_night_report(
    conn: sqlite3.Connection,
    *,
    title: str | None,
    creator: str | None,
    report: dict[str, Any],
    query: dict[str, Any] | None = None,
    raw_answer: str | None = None,
) -> dict[str, Any]:
    ensure_night_report_tables(conn)
    cur = conn.execute(
        """
        INSERT INTO night_report (title, creator, query_json, report_json, raw_answer)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            _night_report_text(title, "今晚报告", 120),
            _night_report_text(creator, "anonymous", 80),
            _json_dump(query or {}),
            _json_dump(report),
            str(raw_answer or "")[:200000] or None,
        ),
    )
    return get_night_report(conn, int(cur.lastrowid)) or {}


def list_night_reports(conn: sqlite3.Connection, *, limit: int = 50) -> list[dict[str, Any]]:
    ensure_night_report_tables(conn)
    limit = max(1, min(int(limit), 200))
    rows = conn.execute(
        """
        SELECT id, title, creator, query_json, share_token, shared_at, created_at
        FROM night_report
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "id": int(r["id"]),
                "title": r["title"],
                "creator": r["creator"],
                "query": _json_load_obj(r["query_json"]),
                "share_token": r["share_token"],
                "shared_at": r["shared_at"],
                "created_at": r["created_at"],
            }
        )
    return out


def get_night_report(conn: sqlite3.Connection, report_id: int) -> dict[str, Any] | None:
    ensure_night_report_tables(conn)
    row = conn.execute(
        """
        SELECT id, title, creator, query_json, report_json, raw_answer, share_token, shared_at, created_at
        FROM night_report
        WHERE id = ?
        """,
        (int(report_id),),
    ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "creator": row["creator"],
        "query": _json_load_obj(row["query_json"]),
        "data": _json_load_obj(row["report_json"]),
        "raw_answer": row["raw_answer"],
        "share_token": row["share_token"],
        "shared_at": row["shared_at"],
        "created_at": row["created_at"],
        "comments": _night_report_comments(conn, int(row["id"])),
    }


def create_night_report_share(conn: sqlite3.Connection, report_id: int) -> str | None:
    ensure_night_report_tables(conn)
    row = conn.execute(
        "SELECT id, share_token FROM night_report WHERE id = ?",
        (int(report_id),),
    ).fetchone()
    if not row:
        return None
    if row["share_token"]:
        return str(row["share_token"])

    for _ in range(8):
        token = secrets.token_urlsafe(12)
        try:
            cur = conn.execute(
                """
                UPDATE night_report
                SET share_token = ?, shared_at = datetime('now')
                WHERE id = ? AND share_token IS NULL
                """,
                (token, int(report_id)),
            )
            if int(cur.rowcount or 0) > 0:
                return token
            existing = conn.execute(
                "SELECT share_token FROM night_report WHERE id = ?",
                (int(report_id),),
            ).fetchone()
            if existing and existing["share_token"]:
                return str(existing["share_token"])
        except sqlite3.IntegrityError:
            continue
    raise RuntimeError("could not allocate night report share token")


def get_night_report_by_share_token(conn: sqlite3.Connection, share_token: str) -> dict[str, Any] | None:
    ensure_night_report_tables(conn)
    token = " ".join(str(share_token or "").split()).strip()
    if not token:
        return None
    row = conn.execute(
        "SELECT id FROM night_report WHERE share_token = ?",
        (token,),
    ).fetchone()
    if not row:
        return None
    return get_night_report(conn, int(row["id"]))


def insert_night_report_comment(
    conn: sqlite3.Connection,
    *,
    report_id: int,
    actor: str | None,
    anchor_key: str | None,
    anchor_label: str | None = None,
    body: str,
) -> dict[str, Any]:
    ensure_night_report_tables(conn)
    cur = conn.execute(
        """
        INSERT INTO night_report_comment (report_id, actor, anchor_key, anchor_label, body)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            int(report_id),
            _night_report_text(actor, "anonymous", 80),
            _night_report_text(anchor_key, "report", 80),
            _night_report_text(anchor_label, "", 120) or None,
            _night_report_text(body, "", 500),
        ),
    )
    row = conn.execute(
        """
        SELECT id, report_id, actor, anchor_key, anchor_label, body, created_at
        FROM night_report_comment
        WHERE id = ?
        """,
        (int(cur.lastrowid),),
    ).fetchone()
    return dict(row) if row else {}


def count_imported_matches_for_puuid(
    conn: sqlite3.Connection,
    puuid: str,
    *,
    persistent_only: bool = True,
) -> int:
    """
    该召唤师在库中已有明细的对局数（按 game_id 去重）。
    与战绩列表 startIndex / begIndex 偏移对齐；仅统计永久入库时排除 ephemeral。
    """
    eph = " AND COALESCE(b.ephemeral, 0) = 0" if persistent_only else ""
    row = conn.execute(
        f"""
        SELECT COUNT(DISTINCT b.game_id)
        FROM battle_detail d
        INNER JOIN battle b ON b.id = d.battle_id
        WHERE d.puuid = ?{eph}
        """,
        (puuid,),
    ).fetchone()
    return int(row[0] if row else 0)
