# -*- coding: utf-8 -*-
"""
LCU = 本机 HTTPS API（127.0.0.1）。

连接凭证两种方式（与 LeagueAkari 一致）：
1) lockfile：传统 Riot 安装目录下单行 lockfile（process:pid:port:password:protocol）
2) 进程命令行：解析 LeagueClientUx.exe / LeagueClient.exe 的启动参数
   --app-port 与口令（--remoting-auth-token 或 --riotclient-auth-token；可分进程，父进程链合并）

WeGame 国服客户端常常没有标准路径的 lockfile，故必须以方式 2 为主。
"""

from __future__ import annotations

import base64
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

# 与 LeagueAkari ux-cmd.ts 一致
_RE_APP_PORT = re.compile(r"--app-port=(\d+)")
_RE_REMOTING = re.compile(r"--remoting-auth-token=([\w\-]+)", re.I)
_RE_REMOTING_LOOSE = re.compile(r"(?:--|/)remoting-auth-token=(\S+)", re.I)
# Akari ux-cmd.ts 亦解析 Riot Client 参数；国服有时口令只出现在 riotclient-auth-token
_RE_RIOTCLIENT_AUTH = re.compile(r"--riotclient-auth-token=([\w\-]+)", re.I)
_RE_RIOTCLIENT_AUTH_LOOSE = re.compile(r"(?:--|/)riotclient-auth-token=(\S+)", re.I)
_RE_APP_PID = re.compile(r"--app-pid=(\d+)")
# 与 LeagueAkari src/shared/data-sources/sgp/utils.ts getSgpServerId 同源（UX 进程命令行）
_RE_REGION = re.compile(r"--region=([\w\-]+)", re.I)
_RE_RSO_PLATFORM_ID = re.compile(r"--rso_platform_id=([\w\-]+)", re.I)
# WeGame / LeagueClientUxRender 常不带 --rso_platform_id，而用 crash-environment 标明大区
_RE_CRASH_ENVIRONMENT = re.compile(r"--crash-environment=([\w\-]+)", re.I)
# Riot Client HTTPS（player-account 等）：与 LeagueAkari ux-cmd.ts 一致
_RE_RIOTCLIENT_APP_PORT = re.compile(r"--riotclient-app-port=(\d+)", re.I)

# 与 config/league-servers.json 中腾讯服 ID 后缀一致（避免把国际服 NA1 等误判为 TENCENT_NA1）
_TENCENT_SHARD_FROM_CRASH_ENV = frozenset(
    {
        "CQ100",
        "HN1",
        "HN10",
        "NJ100",
        "GZ100",
        "BGP2",
        "TJ100",
        "TJ101",
        "PBE",
        "PREPBE",
    }
)


def riot_client_credentials_from_cmd(cmd: str | None) -> tuple[int, str]:
    """从 LeagueClientUx 命令行解析 Riot Client 本地 HTTPS 端口与专用口令。"""
    if not cmd:
        return 0, ""
    pm = _RE_RIOTCLIENT_APP_PORT.search(cmd)
    port = int(pm.group(1)) if pm else 0
    rm = _RE_RIOTCLIENT_AUTH.search(cmd) or _RE_RIOTCLIENT_AUTH_LOOSE.search(cmd)
    tok = rm.group(1).strip('"').rstrip("\\") if rm else ""
    return port, tok


def sgp_server_id_from_ux_command_line(cmd: str | None) -> str | None:
    """
    腾讯：region=TENCENT + rso_platform_id=CQ100 → TENCENT_CQ100。
    国际服：region 即为 SGP 区服键（如 EUW、NA1）。
    WeGame 渲染进程：常见仅有 --crash-environment=CQ100 → TENCENT_CQ100（需命中白名单）。
    """
    if not cmd:
        return None
    rm = _RE_REGION.search(cmd)
    pm = _RE_RSO_PLATFORM_ID.search(cmd)
    region = (rm.group(1) if rm else "").strip().upper()
    rso = (pm.group(1) if pm else "").strip().upper()
    if region == "TENCENT" and rso:
        return f"TENCENT_{rso}"
    if region and region != "TENCENT":
        return region

    cem = _RE_CRASH_ENVIRONMENT.search(cmd)
    if cem:
        tag = cem.group(1).strip().upper()
        if tag in _TENCENT_SHARD_FROM_CRASH_ENV:
            return f"TENCENT_{tag}"
    return None


def default_lockfile_paths() -> list[Path]:
    program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    riot_client = Path(local) / "Riot Games" / "Riot Client" / "Config"
    wegame_roots: list[Path] = []
    wg = Path(r"D:\WeGameApps")
    if wg.is_dir():
        wegame_roots.extend(wg.glob("*/Game/League of Legends/lockfile"))
        wegame_roots.extend(wg.glob("*/LeagueClient/lockfile"))

    candidates = [
        *wegame_roots,
        Path(r"D:\WeGameApps\英雄联盟\Game\League of Legends\lockfile"),
        Path(r"D:\WeGameApps\英雄联盟\LeagueClient\lockfile"),
        Path(program_files) / "League of Legends" / "lockfile",
        Path(program_files_x86) / "League of Legends" / "lockfile",
        Path(program_files) / "Riot Games" / "League of Legends" / "lockfile",
        Path("C:/") / "Riot Games" / "League of Legends" / "lockfile",
        Path(local) / "League of Legends" / "lockfile",
        riot_client.parent / ".." / "LeagueClient" / "lockfile",
    ]
    return [p.resolve() for p in candidates if str(p)]


def parse_lockfile(content: str) -> dict[str, str]:
    """Riot lockfile 单行：process:pid:port:password:protocol（password 内可能有冒号，用最多拆成 5 段）。"""
    raw = content.strip().lstrip("\ufeff").strip()
    parts = raw.split(":", 4)
    if len(parts) < 5:
        raise ValueError("invalid lockfile format")
    return {
        "process": parts[0],
        "pid": parts[1],
        "port": parts[2],
        "password": parts[3],
        "protocol": parts[4].strip(),
    }


def _credentials_from_lockfile_path(p: Path, *, discovery_label: str) -> tuple[str, dict[str, str], dict[str, str]] | None:
    """文件不存在或内容不是合法 lockfile 时返回 None，绝不抛错（避免 WeGame 占位文件）。"""
    try:
        if not p.is_file():
            return None
        raw = p.read_text(encoding="utf-8")
        lf = parse_lockfile(raw)
        if not lf["port"].isdigit():
            return None
        base = f"{lf['protocol']}://127.0.0.1:{lf['port']}"
        meta = {
            "discovery": discovery_label,
            "lockfile_resolved": str(p.resolve()),
            "process": lf["process"],
            "pid": lf["pid"],
            "port": lf["port"],
            "protocol": lf["protocol"],
            "base_url": base,
            "aligned_with": "Riot lockfile (LeagueAkari also supports native install)",
            "ux_command_line": "",
            "sgp_server_id_from_lcu": "",
            "riot_client_port": "0",
            "riot_client_auth_token": "",
        }
        return base, _headers_basic(lf["password"]), meta
    except (ValueError, OSError, UnicodeError):
        return None


def _extract_token_from_cmd(cmd: str) -> str | None:
    """LCU Basic 口令：优先 remoting-auth-token，其次 riotclient-auth-token（同一次启动里可能分行/分进程）。"""
    if not cmd:
        return None
    am = _RE_REMOTING.search(cmd) or _RE_REMOTING_LOOSE.search(cmd)
    if am:
        return am.group(1).strip('"').rstrip("\\")
    rm = _RE_RIOTCLIENT_AUTH.search(cmd) or _RE_RIOTCLIENT_AUTH_LOOSE.search(cmd)
    if rm:
        return rm.group(1).strip('"').rstrip("\\")
    return None


def _walk_parents_for_token(start_pid: int, *, max_depth: int = 12) -> str | None:
    """从给定 OS PID 沿父进程链查找含 token 的命令行（需 psutil）。"""
    try:
        import psutil
    except ImportError:
        return None
    try:
        cur = psutil.Process(start_pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    for _ in range(max_depth):
        try:
            text = " ".join(cur.cmdline() or [])
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            return None
        tok = _extract_token_from_cmd(text)
        if tok:
            return tok
        try:
            cur = cur.parent()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None
        if cur is None or cur.pid <= 4:
            break
    return None


def _finalize_port_and_token(
    port: str, cmdline: str, *, os_pid: int | None = None
) -> tuple[str, str] | None:
    """同一 cmdline 含 token；或 --app-pid 及其父链；或从 os_pid（UX 进程）父链补 token（psutil）。"""
    tok = _extract_token_from_cmd(cmdline)
    if tok:
        return port, tok
    m = _RE_APP_PID.search(cmdline)
    if m:
        try:
            hint_pid = int(m.group(1))
        except ValueError:
            hint_pid = None
        if hint_pid is not None:
            tok2 = _walk_parents_for_token(hint_pid)
            if tok2:
                return port, tok2
    if os_pid is not None:
        tok3 = _walk_parents_for_token(os_pid)
        if tok3:
            return port, tok3
    return None


def _parse_cmdline_lcu(cmdline: str, *, os_pid: int | None = None) -> tuple[str, str] | None:
    """解析 League UX --app-port；口令可与 token 不在同一字符串（父进程合并）。"""
    pm = _RE_APP_PORT.search(cmdline)
    if not pm:
        return None
    return _finalize_port_and_token(pm.group(1), cmdline, os_pid=os_pid)


def _psutil_lcu_process_priority(exe_name: str) -> int:
    """越小越优先：主 UX 含 region/rso；Render 往往只有 crash-environment。"""
    n = (exe_name or "").lower()
    if n == "leagueclientux.exe":
        return 0
    if "leagueclientuxrender" in n:
        return 2
    if "leagueclientuxhelper" in n:
        return 3
    if "leagueclient" in n:
        return 1
    return 9


def _discover_via_psutil() -> tuple[str, str, str, str, str | None] | None:
    """优先：psutil 读 cmdline；多命中时优先 LeagueClientUx.exe 而非 Render。"""
    try:
        import psutil
    except ImportError:
        logger.debug("psutil not installed, skipping")
        return None
    candidates: list[tuple[int, str, str, str, str, str]] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pid = proc.info["pid"]
            name = proc.info.get("name") or ""
            cmd = " ".join(proc.cmdline() or [])
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
        parsed = _parse_cmdline_lcu(cmd, os_pid=pid)
        if not parsed:
            continue
        port, tok = parsed
        pid_m = _RE_APP_PID.search(cmd)
        guess = pid_m.group(1) if pid_m else str(pid)
        pri = _psutil_lcu_process_priority(name)
        candidates.append((pri, port, tok, name, guess, cmd))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    _, port, tok, name, guess, cmd = candidates[0]
    return port, tok, f"psutil:{name}", guess, cmd


def _powershell_command_lines(exe_name: str) -> list[str]:
    """Windows: 用 Where-Object 按进程名取 CommandLine，避免 -Filter 引号在部分环境下失效。"""
    if os.name != "nt":
        return []
    exe_esc = exe_name.replace("'", "''")
    ps = (
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq '%s' } "
        "| Select-Object -ExpandProperty CommandLine"
    ) % exe_esc
    kw: dict[str, Any] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            **kw,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return []
    if r.returncode != 0:
        return []
    lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    return lines


# 全盘扫描：JSON 易因引号/长度损坏，改用 NUL 分隔传回 Python
_PS_SCAN_LCU = r"""
$out = @()
Get-CimInstance Win32_Process | ForEach-Object {
  $cl = $_.CommandLine
  if ([string]::IsNullOrEmpty($cl)) { return }
  if ($cl -match '--app-port=\d+') {
    $out += $cl
  }
}
if ($out.Count -eq 0) { '' } else { $out -join [char]0 }
"""


def _run_powershell(script: str, timeout: float = 45.0) -> str:
    kw: dict[str, Any] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script.strip()],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **kw,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        logger.debug("PowerShell run failed: %s", e)
        return ""
    if r.returncode != 0 and (r.stderr or "").strip():
        logger.debug("PowerShell stderr: %s", r.stderr[:500])
    return (r.stdout or "").strip()


def _powershell_scan_all_lcu_cmdlines() -> list[str]:
    raw = _run_powershell(_PS_SCAN_LCU, timeout=50.0)
    if not raw:
        return []
    parts = raw.split("\x00")
    return [p.strip() for p in parts if p.strip()]


def _wmic_command_lines(exe_name: str) -> list[str]:
    """Fallback when PowerShell is unavailable."""
    if os.name != "nt":
        return []
    kw: dict[str, Any] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            ["wmic", "process", "where", f"name='{exe_name}'", "get", "CommandLine"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            **kw,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    out: list[str] = []
    for line in (r.stdout or "").splitlines():
        s = line.strip()
        if not s or s.lower() == "commandline":
            continue
        if "--app-port" in s:
            out.append(s)
    return out


def _wmic_scan_lcu_by_commandline() -> list[str]:
    """含 --app-port 的任意进程（不按 exe 名过滤）。"""
    if os.name != "nt":
        return []
    kw: dict[str, Any] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            [
                "wmic",
                "process",
                "where",
                "CommandLine like '%--app-port=%'",
                "get",
                "CommandLine",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            **kw,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    out: list[str] = []
    for line in (r.stdout or "").splitlines():
        s = line.strip()
        if not s or s.lower() == "commandline":
            continue
        if "--app-port" in s:
            out.append(s)
    return out


def discover_lcu_via_process() -> tuple[str, str, str, str, str | None] | None:
    """
    返回 (port, auth_token, source_label, app_pid_or_empty, ux_command_line_or_none)。
    顺序：psutil → 按 exe 名 → 全盘 PowerShell → wmic。
    """
    hit = _discover_via_psutil()
    if hit:
        return hit

    for exe in ("LeagueClientUx.exe", "LeagueClientUxRender.exe", "LeagueClient.exe"):
        cmdlines = _powershell_command_lines(exe)
        if not cmdlines:
            cmdlines = _wmic_command_lines(exe)
        for cmd in cmdlines:
            parsed = _parse_cmdline_lcu(cmd)
            if not parsed:
                continue
            port, tok = parsed
            pid_m = _RE_APP_PID.search(cmd)
            pid_guess = pid_m.group(1) if pid_m else ""
            return port, tok, exe, pid_guess, cmd

    for cmd in _powershell_scan_all_lcu_cmdlines():
        parsed = _parse_cmdline_lcu(cmd)
        if not parsed:
            continue
        port, tok = parsed
        pid_m = _RE_APP_PID.search(cmd)
        return port, tok, "GlobalProcessScan(PowerShell)", pid_m.group(1) if pid_m else "", cmd

    for cmd in _wmic_scan_lcu_by_commandline():
        parsed = _parse_cmdline_lcu(cmd)
        if not parsed:
            continue
        port, tok = parsed
        pid_m = _RE_APP_PID.search(cmd)
        return port, tok, "GlobalProcessScan(WMIC)", pid_m.group(1) if pid_m else "", cmd

    return None


def _headers_basic(password: str) -> dict[str, str]:
    token = base64.b64encode(f"riot:{password}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def resolve_lcu_session(lockfile_path_config: str | None) -> tuple[str, dict[str, str], dict[str, str]]:
    """
    返回 (base_url, headers, public_meta)。

    与 LeagueAkari 运行时一致：**客户端已启动时优先用进程命令行**（LeagueClientUx.exe），
    避免 WeGame 目录里存在同名但非 Riot 格式的 lockfile 占位文件抢先被误读。
    """
    cfg = (lockfile_path_config or "").strip()

    proc = discover_lcu_via_process()
    if proc is not None:
        port, tok, exe, app_pid, ux_cmd = proc
        base = f"https://127.0.0.1:{port}"
        ux_safe = (ux_cmd or "")[:12000]
        sgp_sid = sgp_server_id_from_ux_command_line(ux_cmd)
        rc_port, rc_tok = riot_client_credentials_from_cmd(ux_cmd)
        meta = {
            "discovery": "process_command_line",
            "source_process": exe,
            "app_pid_arg": app_pid or "(n/a)",
            "port": port,
            "protocol": "https",
            "base_url": base,
            "lockfile_resolved": "(not used)",
            "aligned_with": "LeagueAkari ux-cmd.ts (--app-port + remoting/riotclient token; parent merge)",
            "ux_command_line": ux_safe,
            "sgp_server_id_from_lcu": sgp_sid or "",
            "riot_client_port": str(rc_port),
            "riot_client_auth_token": rc_tok,
        }
        return base, _headers_basic(tok), meta

    if cfg:
        hit = _credentials_from_lockfile_path(Path(cfg), discovery_label="lockfile_configured")
        if hit:
            return hit

    for p in default_lockfile_paths():
        hit = _credentials_from_lockfile_path(p, discovery_label="lockfile_auto_scan")
        if hit:
            return hit

    hint = (
        "No LCU credentials: could not get --app-port with a usable token "
        "(remoting-auth-token / riotclient-auth-token, including parent-process merge), "
        "and no valid Riot lockfile was found."
        + (f" Configured lockfile invalid/missing: {cfg}." if cfg else "")
        + " Try: pip install psutil (strongly recommended on CN client). "
        "Run backend as Administrator. Ensure League main UI is open. "
        "Temporarily allow Python in antivirus."
    )
    raise FileNotFoundError(hint)


def read_lcu_connection_info(lockfile_path: str | None = None) -> dict[str, str]:
    _, _, meta = resolve_lcu_session(lockfile_path)
    return meta


class LcuClient:
    """LCU HTTP 客户端（lockfile 或进程命令行，与 LeagueAkari 同源策略）。"""

    def __init__(
        self,
        lockfile_path: str | None = None,
        timeout: float = 15.0,
        verify_ssl: bool = False,
    ):
        base_url, headers, meta = resolve_lcu_session(lockfile_path)
        self.base_url = base_url
        self._headers = headers
        self.connection_meta = meta
        self._timeout = timeout
        self._verify = verify_ssl
        self._session = requests.Session()

    def request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        url = f"{self.base_url}{path}"
        kwargs.setdefault("timeout", self._timeout)
        kwargs.setdefault("verify", self._verify)
        kwargs.setdefault("headers", self._headers)
        return self._session.request(method, url, **kwargs)

    def get_asset(self, path: str) -> requests.Response:
        """
        拉取 LCU 静态资源（PNG 等），与 LeagueAkari ChampionIcon 使用的路径一致：
        /lol-game-data/assets/v1/champion-icons/<id>.png
        不使用 JSON Accept，避免客户端返回异常。
        """
        url = f"{self.base_url}{path}"
        auth = self._headers.get("Authorization") or ""
        headers = {"Authorization": auth, "Accept": "*/*"}
        return self._session.get(url, headers=headers, timeout=self._timeout, verify=self._verify)

    def get_json(self, path: str, params: dict | None = None) -> Any:
        r = self.request("GET", path, params=params)
        r.raise_for_status()
        if not r.content:
            return None
        return r.json()

    def get_summoner_by_name(self, name: str) -> dict:
        from urllib.parse import quote

        safe = quote(name)
        return self.get_json(f"/lol-summoner/v1/summoners?name={safe}")

    def get_player_account_aliases_lookup(self, game_name: str, tag_line: str) -> Any:
        """
        Riot 账号解析：gameName + tagLine -> [{puuid, alias}, ...]
        优先请求 Riot Client 端口（LeagueAkari SearchSummonerModal 同源），失败再试 LCU 同源路径。
        """
        gn = (game_name or "").strip()
        tl = (tag_line or "").strip()
        if not gn or not tl:
            raise ValueError("game_name 与 tag_line 不能为空")
        params = {"gameName": gn, "tagLine": tl}
        meta = self.connection_meta
        rc_port = int(meta.get("riot_client_port") or 0)
        rc_tok = (meta.get("riot_client_auth_token") or "").strip()
        errors: list[str] = []
        url_rc = f"https://127.0.0.1:{rc_port}/player-account/aliases/v1/lookup" if rc_port else ""
        if url_rc:
            for label, headers in (
                ("riot-client-auth", _headers_basic(rc_tok) if rc_tok else None),
                ("lcu-basic-on-riot-port", self._headers),
            ):
                if headers is None:
                    continue
                try:
                    r = self._session.get(
                        url_rc,
                        params=params,
                        headers=headers,
                        timeout=self._timeout,
                        verify=self._verify,
                    )
                    if r.status_code == 200:
                        return r.json() if r.content else []
                    errors.append(f"{label}: HTTP {r.status_code}")
                except Exception as e:
                    errors.append(f"{label}: {e}")
        try:
            r = self.request("GET", "/player-account/aliases/v1/lookup", params=params)
            r.raise_for_status()
            return r.json() if r.content else []
        except Exception as e:
            hint = ("（已尝试：" + "；".join(errors) + "）") if errors else ""
            raise RuntimeError(f"player-account 查询失败，请确认客户端已登录。{hint} 详情：{e}") from e

    def get_league_session_token(self) -> str:
        """与 LeagueAkari lol-league-session/v1/league-session-token 一致，供 SGP summoner-ledge 使用。"""
        r = self.request("GET", "/lol-league-session/v1/league-session-token")
        r.raise_for_status()
        ct = (r.headers.get("Content-Type") or "").lower()
        if "json" in ct:
            data = r.json()
            if isinstance(data, str):
                return data.strip()
            return str(data).strip()
        text = (r.text or "").strip()
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            try:
                import json as _json

                return str(_json.loads(text)).strip()
            except Exception:
                pass
        return text

    def get_current_summoner(self) -> dict:
        return self.get_json("/lol-summoner/v1/current-summoner")

    def get_entitlements_token(self) -> dict:
        """与 LeagueAkari 一致：Authorization Bearer 使用其中的 accessToken。"""
        return self.get_json("/entitlements/v1/token") or {}

    def get_match_history_page(self, puuid: str, beg_index: int, end_index: int) -> dict:
        return self.get_json(
            f"/lol-match-history/v1/products/lol/{puuid}/matches",
            params={"begIndex": beg_index, "endIndex": end_index},
        )

    def get_game(self, game_id: int) -> dict:
        return self.get_json(f"/lol-match-history/v1/games/{game_id}")
