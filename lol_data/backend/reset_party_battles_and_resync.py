# -*- coding: utf-8 -*-
"""
备份当前 SQLite → 清空 battle / battle_detail（保留 user）→ 依次为每名已绑定玩家同步战绩。

默认：party_only=True（仅开黑局）、max_games=200；与 settings.json 中 sync 一致时可不传参。
需在英雄联盟客户端已登录、LCU（及可选 SGP）可用时运行。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from config import database_abs_path, load_settings  # noqa: E402
from db import (  # noqa: E402
    delete_all_data,
    ensure_battle_detail_schema,
    ensure_battle_ephemeral_schema,
    get_conn,
    list_users,
)
from match_history_sync import sync_user_matches  # noqa: E402


def _backup_db(db_path: Path) -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"lol_stats_backup_{ts}.db"
    shutil.copy2(db_path, dest)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description="备份库、清空战绩、依次同步所有绑定玩家")
    ap.add_argument(
        "--settings",
        default=None,
        help="settings.json 路径（默认 lol_data/config/settings.json）",
    )
    ap.add_argument("--max-games", type=int, default=200, help="每名玩家最多扫描的对局条数（默认 200）")
    ap.add_argument(
        "--party-only",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="仅导入开黑局（默认开启）；使用 --no-party-only 则导入列表中的全部对局",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将执行的操作，不写备份、不清库、不同步",
    )
    ap.add_argument(
        "--sync-only",
        action="store_true",
        help="跳过备份与清库，仅补迁移列并依次为全员同步（用于清库后同步失败时的补救）",
    )
    args = ap.parse_args()

    settings = load_settings(args.settings)
    db_path = database_abs_path(settings)
    sync_cfg = settings.get("sync") or {}

    if not db_path.is_file():
        print(f"错误：数据库文件不存在: {db_path}", file=sys.stderr)
        return 1

    with get_conn(db_path) as conn:
        users = list_users(conn)

    if not users:
        print("错误：尚无绑定玩家（user 表为空），请先绑定账号。", file=sys.stderr)
        return 1

    users_sorted = sorted(users, key=lambda u: int(u["id"]))
    party_only = bool(args.party_only)
    max_games = int(args.max_games)

    print("即将执行：")
    print(f"  数据库: {db_path}")
    print(f"  绑定玩家数: {len(users_sorted)}（按 id 依次同步）")
    print(f"  party_only={party_only}  max_games={max_games}")
    print(f"  settings.sync 摘要: {json.dumps(sync_cfg, ensure_ascii=False)}")

    if args.dry_run:
        print("[dry-run] 已跳过备份、清库与同步。")
        return 0

    if args.sync_only:
        print("[sync-only] 跳过备份与清库。")
    else:
        backup_path = _backup_db(db_path)
        print(f"已备份到: {backup_path}")
        with get_conn(db_path) as conn:
            delete_all_data(conn)
        print("已清空 battle / battle_detail（user 保留）。")

    with get_conn(db_path) as conn:
        ensure_battle_detail_schema(conn)
        ensure_battle_ephemeral_schema(conn)

    for i, u in enumerate(users_sorted, start=1):
        uid = int(u["id"])
        name = u.get("display_name") or ""
        puuid = u.get("puuid") or ""
        print(f"\n[{i}/{len(users_sorted)}] 同步 user_id={uid} display_name={name!r} ...")
        try:
            r = sync_user_matches(
                db_path,
                settings,
                puuid,
                max_games=max_games,
                party_only=party_only,
            )
        except Exception as e:
            print(f"  异常: {e}", file=sys.stderr)
            continue
        ok = r.get("ok")
        print(
            f"  ok={ok} source={r.get('match_history_source')} "
            f"imported={r.get('imported_battles')} merged={r.get('merged_detail_into_existing_battle')} "
            f"scanned={r.get('scanned_games')} skipped_party={r.get('skipped_not_party')} "
            f"skipped_dup={r.get('skipped_already_have_detail')}"
        )
        if not ok:
            print(f"  error: {r.get('error')}", file=sys.stderr)
        errs = r.get("errors") or []
        for line in errs[:5]:
            print(f"  warn: {line}", file=sys.stderr)
        if len(errs) > 5:
            print(f"  ... 另有 {len(errs) - 5} 条 errors", file=sys.stderr)

    print("\n全部账号已轮询一遍。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
