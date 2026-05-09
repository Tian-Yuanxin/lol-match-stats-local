#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按 database/champions_zh_CN.json 批量修正 battle_detail.champion_name。
用法（在 lol_data 目录下）:
  python backend/backfill_champion_names.py
或:
  cd backend && python backfill_champion_names.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from config import database_abs_path, load_settings
from db import backfill_battle_detail_champion_names, get_conn, load_champions_zh_cn_from_disk


def main() -> None:
    settings = load_settings()
    db_path = database_abs_path(settings)
    cmap = load_champions_zh_cn_from_disk(db_path)
    if not cmap:
        print(f"未找到 {db_path.parent / 'champions_zh_CN.json'}，退出")
        sys.exit(1)
    with get_conn(db_path) as conn:
        n = backfill_battle_detail_champion_names(conn, cmap)
    print(f"battle_detail 已修正 {n} 行（共载入 {len(cmap)} 个英雄名，数据库: {db_path}）")


if __name__ == "__main__":
    main()
