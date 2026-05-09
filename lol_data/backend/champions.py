# -*- coding: utf-8 -*-
"""英雄 ID → 中文名（Data Dragon 缓存）。"""

from __future__ import annotations

import json
from pathlib import Path

import requests

CACHE_NAME = "champions_zh_CN.json"
ICON_KEYS_CACHE = "champion_icon_keys.json"
# 版本号可偶尔手动更新；不影响核心逻辑
DDRAGON_VERSION = "14.23.1"


def champions_cache_path(db_dir: Path) -> Path:
    return db_dir / CACHE_NAME


def champion_icon_keys_path(db_dir: Path) -> Path:
    """champion_id -> Data Dragon 图片文件名（如 Aatrox），用于客户端未登录时的图标。"""
    return db_dir / ICON_KEYS_CACHE


def _fetch_champion_data_zh_cn() -> tuple[dict[int, str], dict[int, str]] | None:
    """从 Data Dragon 拉取 zh_CN champion.json；返回 (id->中文名, id->英文 id 用于 img/champion/{id}.png)。"""
    url = f"https://ddragon.leagueoflegends.com/cdn/{DDRAGON_VERSION}/data/zh_CN/champion.json"
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        data = r.json()["data"]
    except Exception:
        return None

    id_to_name: dict[int, str] = {}
    id_to_icon_id: dict[int, str] = {}
    for _, champ in data.items():
        cid = int(champ["key"])
        id_to_name[cid] = champ["name"]
        id_to_icon_id[cid] = str(champ.get("id") or "")
    return id_to_name, id_to_icon_id


def _write_icon_keys_only(db_dir: Path, id_to_icon_id: dict[int, str]) -> None:
    db_dir.mkdir(parents=True, exist_ok=True)
    path = champion_icon_keys_path(db_dir)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in id_to_icon_id.items()}, f, ensure_ascii=False, indent=0)


def load_or_fetch_icon_key_map(db_dir: Path) -> dict[int, str]:
    """
    champion_id -> Data Dragon 资源 id（文件名）。
    若仅有 champions_zh_CN.json、尚无本文件，则联网拉取一次并写入（不覆盖已有中文名缓存）。
    """
    path = champion_icon_keys_path(db_dir)
    if path.is_file():
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {int(k): v for k, v in raw.items() if v}

    parsed = _fetch_champion_data_zh_cn()
    if not parsed:
        return {}

    id_to_name, id_to_icon_id = parsed
    _write_icon_keys_only(db_dir, id_to_icon_id)

    name_path = champions_cache_path(db_dir)
    if not name_path.is_file():
        db_dir.mkdir(parents=True, exist_ok=True)
        with open(name_path, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in id_to_name.items()}, f, ensure_ascii=False, indent=0)

    return id_to_icon_id


def load_or_fetch_champion_map(db_dir: Path) -> dict[int, str]:
    """返回 champion_id -> 中文名。"""
    path = champions_cache_path(db_dir)
    if path.is_file():
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {int(k): v for k, v in raw.items()}

    parsed = _fetch_champion_data_zh_cn()
    if not parsed:
        return {}

    id_to_name, id_to_icon_id = parsed
    db_dir.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in id_to_name.items()}, f, ensure_ascii=False, indent=0)
    _write_icon_keys_only(db_dir, id_to_icon_id)

    return id_to_name


def ddragon_champion_icon_url(champion_id: int, icon_id: str) -> str:
    """_square_ 英雄头像 PNG（需客户端外可访问网络）。"""
    key = icon_id.strip()
    if not key:
        return ""
    return f"https://ddragon.leagueoflegends.com/cdn/{DDRAGON_VERSION}/img/champion/{key}.png"


def communitydragon_champion_icon_url(champion_id: int) -> str:
    """按数字 ID 回退（新英雄可能先于本地 DDRAGON_VERSION 入库）。"""
    return (
        "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/"
        f"v1/champion-icons/{champion_id}.png"
    )


def champion_name(cid: int, cmap: dict[int, str]) -> str:
    return cmap.get(cid, f"英雄{cid}")
