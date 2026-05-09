#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
One command to start backend + frontend (same as start.bat, no extra CMD windows).

Usage:
  python run.py                  # pip deps, backend :5050, Vite :5173
  python run.py --backend-only   # API only
  python run.py --open-browser   # also open default browser to frontend
  python run.py --skip-pip
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
REQ = ROOT / "requirements.txt"
BACKEND_PORT = int(os.environ.get("FLASK_PORT", "5050"))
FRONTEND_URL = "http://127.0.0.1:5173/"
PING_URL = f"http://127.0.0.1:{BACKEND_PORT}/api/ping"


def _ensure_pip() -> None:
    if not REQ.is_file():
        return
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "-r", str(REQ)],
        cwd=str(ROOT),
    )
    if r.returncode != 0:
        print("[warn] pip install failed; try: python -m pip install -r requirements.txt")


def _ensure_node_modules() -> None:
    nm = FRONTEND_DIR / "node_modules"
    if nm.is_dir():
        return
    print("[info] First run: npm install ...")
    shell = os.name == "nt"
    r = subprocess.run("npm install", cwd=str(FRONTEND_DIR), shell=shell)
    if r.returncode != 0:
        sys.exit("[error] npm install failed. Install Node.js and retry.")


def _wait_backend(timeout: float = 60.0) -> bool:
    try:
        import urllib.error
        import urllib.request
    except ImportError:
        time.sleep(3)
        return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(PING_URL, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.4)
    return False


def _terminate(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> None:
    ap = argparse.ArgumentParser(description="Start LOL stats Flask + Vite")
    ap.add_argument("--backend-only", action="store_true", help="Only Flask on :5050")
    ap.add_argument("--open-browser", action="store_true", help="Open default browser to frontend URL")
    ap.add_argument("--skip-pip", action="store_true", help="Skip pip install -r requirements.txt")
    args = ap.parse_args()

    if not args.skip_pip:
        _ensure_pip()

    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONUNBUFFERED", "1")
    # Single process: launcher can Ctrl+C without leaving Werkzeug reloader children
    env.setdefault("FLASK_USE_RELOADER", "0")

    backend = subprocess.Popen(
        [sys.executable, "-u", str(BACKEND_DIR / "app.py")],
        cwd=str(BACKEND_DIR),
        env=env,
    )

    frontend: subprocess.Popen | None = None
    if not args.backend_only:
        _ensure_node_modules()
        shell = os.name == "nt"
        frontend = subprocess.Popen(
            "npm run dev",
            cwd=str(FRONTEND_DIR),
            env=env,
            shell=shell,
        )

    print(f"[info] Backend PID {backend.pid}  http://127.0.0.1:{BACKEND_PORT}")
    if frontend:
        print(f"[info] Frontend PID {frontend.pid}  {FRONTEND_URL}")
    print("[info] Press Ctrl+C to stop.\n")

    if _wait_backend():
        print("[ok] Backend responded:", PING_URL)
    else:
        print("[warn] Backend ping timeout; check errors above. Frontend proxy may fail.")

    if not args.backend_only and args.open_browser:
        import webbrowser

        time.sleep(1)
        webbrowser.open(FRONTEND_URL)

    try:
        while True:
            if backend.poll() is not None:
                code = backend.returncode
                print(f"[info] Backend exited ({code})")
                break
            if frontend is not None and frontend.poll() is not None:
                code = frontend.returncode
                print(f"[info] Frontend exited ({code})")
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[info] Shutting down...")
    finally:
        _terminate(frontend)
        _terminate(backend)


if __name__ == "__main__":
    main()
