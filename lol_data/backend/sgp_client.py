# -*- coding: utf-8 -*-
"""SGP 战绩查询客户端（与 LeagueAkari LeagueSgpApi 路径对齐）。"""

from __future__ import annotations

from typing import Any

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 与参考工程 LeagueSgpApi.USER_AGENT 保持一致的用户代理风格
DEFAULT_UA = "LeagueOfLegendsClient/14.13.596.7996 (rcp-be-lol-match-history)"


def _sub_id(sgp_server_id: str) -> str:
    """腾讯服 TENCENT_XXX → XXX。"""
    if sgp_server_id.upper().startswith("TENCENT_"):
        return sgp_server_id.split("_", 1)[1]
    return sgp_server_id


class SgpClient:
    def __init__(
        self,
        entitlement_token: str,
        timeout: float = 12.5,
        verify_ssl: bool = True,
        user_agent: str = DEFAULT_UA,
    ):
        self._token = entitlement_token
        self._timeout = timeout
        self._verify = verify_ssl
        self._ua = user_agent
        self._session = requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "User-Agent": self._ua,
            "Accept": "application/json",
        }

    def get_match_history_summary(
        self,
        match_history_base: str,
        sgp_server_id: str,
        player_puuid: str,
        start_index: int,
        count: int,
        tag: str | None = None,
    ) -> dict[str, Any]:
        base = match_history_base.rstrip("/")
        params: dict[str, Any] = {"startIndex": start_index, "count": count}
        if tag:
            params["tag"] = tag
        r = self._session.get(
            f"{base}/match-history-query/v1/products/lol/player/{player_puuid}/SUMMARY",
            params=params,
            headers=self._headers(),
            timeout=self._timeout,
            verify=self._verify,
        )
        r.raise_for_status()
        return r.json()

    def get_game_details(self, match_history_base: str, sgp_server_id: str, game_id: int) -> dict[str, Any]:
        base = match_history_base.rstrip("/")
        sub = _sub_id(sgp_server_id).upper()
        path = f"/match-history-query/v1/products/lol/{sub}_{game_id}/DETAILS"
        r = self._session.get(
            f"{base}{path}",
            headers=self._headers(),
            timeout=self._timeout,
            verify=self._verify,
        )
        r.raise_for_status()
        return r.json()
