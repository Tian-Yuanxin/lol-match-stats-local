# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import base64
import copy
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


DEFAULT_SSH_HOST = "aliyun"
DEFAULT_REMOTE_SETTINGS = "/home/admin/lol-stats/config/settings.json"
DEFAULT_SERVICE = "lol-stats"


REMOTE_UPDATE_SCRIPT = r"""
import json
import shutil
import sys
import time
from pathlib import Path


def update_settings_document(settings, entitlement_token, league_session_token):
    root = dict(settings or {})
    sgp = dict(root.get("sgp") or {})
    sgp["enabled"] = True
    sgp["entitlement_token"] = entitlement_token
    sgp["league_session_token"] = league_session_token or ""
    sgp["auto_entitlement_from_lcu"] = False
    root["sgp"] = sgp
    return root


payload = json.load(sys.stdin)
settings_path = Path(payload.get("settings_path") or "").expanduser()
if not settings_path:
    raise SystemExit("missing settings_path")
if not settings_path.is_file():
    raise SystemExit("settings_path does not exist: %s" % settings_path)

entitlement_token = (payload.get("entitlement_token") or "").strip()
league_session_token = (payload.get("league_session_token") or "").strip()
if not entitlement_token:
    raise SystemExit("missing entitlement_token")

with settings_path.open("r", encoding="utf-8") as f:
    current = json.load(f)

backup_path = settings_path.with_name(
    settings_path.name + ".bak." + time.strftime("%Y%m%d-%H%M%S")
)
shutil.copy2(settings_path, backup_path)

updated = update_settings_document(
    current,
    entitlement_token=entitlement_token,
    league_session_token=league_session_token,
)
tmp_path = settings_path.with_suffix(settings_path.suffix + ".tmp")
with tmp_path.open("w", encoding="utf-8") as f:
    json.dump(updated, f, ensure_ascii=False, indent=2)
    f.write("\n")
tmp_path.replace(settings_path)

print(json.dumps({"ok": True, "backup": str(backup_path)}, ensure_ascii=False))
"""


def redact_token(token: str) -> str:
    token = (token or "").strip()
    if len(token) <= 8:
        return "<redacted>"
    return f"{token[:4]}...{token[-4:]}"


def update_settings_document(
    settings: dict[str, Any],
    *,
    entitlement_token: str,
    league_session_token: str = "",
) -> dict[str, Any]:
    updated = copy.deepcopy(settings or {})
    sgp = dict(updated.get("sgp") or {})
    sgp["enabled"] = True
    sgp["entitlement_token"] = entitlement_token.strip()
    sgp["league_session_token"] = (league_session_token or "").strip()
    sgp["auto_entitlement_from_lcu"] = False
    updated["sgp"] = sgp
    return updated


def build_remote_payload(
    *,
    entitlement_token: str,
    league_session_token: str,
    settings_path: str,
) -> dict[str, str]:
    entitlement_token = (entitlement_token or "").strip()
    league_session_token = (league_session_token or "").strip()
    settings_path = (settings_path or "").strip()
    if not entitlement_token:
        raise ValueError("missing entitlement token")
    if not settings_path:
        raise ValueError("missing remote settings path")
    return {
        "settings_path": settings_path,
        "entitlement_token": entitlement_token,
        "league_session_token": league_session_token,
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _load_lcu_tokens(repo_root: Path) -> tuple[str, str]:
    backend_dir = repo_root / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from config import load_settings  # type: ignore
    from lcu_client import LcuClient  # type: ignore

    settings = load_settings()
    lcu = settings.get("lcu") or {}
    client = LcuClient(
        lockfile_path=lcu.get("lockfile_path") or None,
        timeout=float(lcu.get("timeout_seconds") or 15),
        verify_ssl=bool(lcu.get("verify_ssl")),
    )

    entitlements = client.get_entitlements_token() or {}
    entitlement_token = (entitlements.get("accessToken") or "").strip()
    if not entitlement_token:
        raise RuntimeError("LCU /entitlements/v1/token did not return accessToken")

    league_session_token = ""
    try:
        league_session_token = (client.get_league_session_token() or "").strip()
    except Exception:
        # The match-history SGP path uses entitlement_token. League session token is
        # useful for some summoner-ledge calls, but should not block pushing.
        league_session_token = ""

    return entitlement_token, league_session_token


def _run(
    args: list[str],
    *,
    input_text: str | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _remote_python_command(script: str) -> str:
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return "python3.11 -c " + shlex.quote(
        "import base64; exec(base64.b64decode(%r).decode('utf-8'))" % encoded
    )


def push_remote_settings(
    *,
    ssh_host: str,
    payload: dict[str, str],
    timeout: int,
) -> dict[str, Any]:
    proc = _run(
        ["ssh", ssh_host, _remote_python_command(REMOTE_UPDATE_SCRIPT)],
        input_text=json.dumps(payload, ensure_ascii=False),
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "remote settings update failed").strip())
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:
        raise RuntimeError("remote settings update returned invalid output: %s" % proc.stdout) from exc


def restart_and_verify_service(*, ssh_host: str, service: str, timeout: int) -> str:
    service_q = shlex.quote(service)
    cmd = (
        f"sudo systemctl restart {service_q} && "
        "sleep 3 && "
        f"systemctl is-active {service_q} && "
        "curl -sS --max-time 10 http://127.0.0.1:5050/api/ping"
    )
    proc = _run(["ssh", ssh_host, cmd], timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "service restart failed").strip())
    return proc.stdout.strip()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read SGP token from local League client and push it to the server."
    )
    parser.add_argument("--ssh-host", default=DEFAULT_SSH_HOST, help="SSH alias or host, default: aliyun")
    parser.add_argument(
        "--settings-path",
        default=DEFAULT_REMOTE_SETTINGS,
        help="Remote config/settings.json path",
    )
    parser.add_argument("--service", default=DEFAULT_SERVICE, help="Remote systemd service")
    parser.add_argument("--no-restart", action="store_true", help="Update settings but do not restart service")
    parser.add_argument("--dry-run", action="store_true", help="Fetch token only; do not update server")
    parser.add_argument("--timeout", type=int, default=60, help="SSH command timeout seconds")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = _repo_root()

    print("[1/3] Reading token from local League client...")
    try:
        entitlement_token, league_session_token = _load_lcu_tokens(repo_root)
    except Exception as exc:
        print("[ERROR] Could not read token from local League client.")
        print("        Make sure League client is open and logged in, then run this script again.")
        print("        If it still fails, try running this terminal as Administrator.")
        print("        Detail:", exc)
        return 2
    print(
        "[ok] entitlement_token:",
        redact_token(entitlement_token),
        "length=",
        len(entitlement_token),
    )
    if league_session_token:
        print(
            "[ok] league_session_token:",
            redact_token(league_session_token),
            "length=",
            len(league_session_token),
        )
    else:
        print("[warn] league_session_token not available; continuing with entitlement_token")

    payload = build_remote_payload(
        entitlement_token=entitlement_token,
        league_session_token=league_session_token,
        settings_path=args.settings_path,
    )

    if args.dry_run:
        print("[dry-run] Server settings were not changed.")
        return 0

    print("[2/3] Updating remote settings via ssh %s..." % args.ssh_host)
    try:
        result = push_remote_settings(ssh_host=args.ssh_host, payload=payload, timeout=args.timeout)
    except Exception as exc:
        print("[ERROR] Remote settings update failed.")
        print("        Make sure ssh %s works and the server path is correct." % args.ssh_host)
        print("        Detail:", exc)
        return 3
    print("[ok] remote settings updated; backup:", result.get("backup") or "(unknown)")

    if args.no_restart:
        print("[skip] Service restart skipped. Run: sudo systemctl restart %s" % args.service)
        return 0

    print("[3/3] Restarting %s and verifying local API..." % args.service)
    try:
        output = restart_and_verify_service(
            ssh_host=args.ssh_host,
            service=args.service,
            timeout=args.timeout,
        )
    except Exception as exc:
        print("[ERROR] Service restart or API verification failed.")
        print("        Detail:", exc)
        return 4
    print(output)
    print("[done] PUUID direct sync can now use the pushed SGP token until it expires.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
