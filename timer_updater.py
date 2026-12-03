"""Auto-updater ringan untuk Timer Desktop via GitHub Releases (stdlib only)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

APP_VERSION = "1.0.0"
DEFAULT_REPO = "Mubaleghjoss/timer-public"
ASSET_NAME = "Timer.exe"


def parse_version(raw: str) -> tuple[int, ...]:
    cleaned = (raw or "").strip().lstrip("vV")
    if not cleaned:
        return (0,)
    parts: list[int] = []
    for seg in re.split(r"[.\-+]", cleaned):
        digits = re.match(r"^\d+", seg)
        if digits:
            parts.append(int(digits.group(0)))
        else:
            break
    return tuple(parts) if parts else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    a = list(parse_version(latest))
    b = list(parse_version(current))
    n = max(len(a), len(b))
    a.extend([0] * (n - len(a)))
    b.extend([0] * (n - len(b)))
    return tuple(a) > tuple(b)


def check_for_update(
    repo: str = DEFAULT_REPO,
    current_version: str = APP_VERSION,
    timeout: int = 8,
) -> dict:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"TimerDesktop/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"ok": False, "error": "Belum ada rilis di GitHub."}
        return {"ok": False, "error": f"Gagal memeriksa update (HTTP {exc.code})."}
    except Exception as exc:
        return {"ok": False, "error": f"Tidak terhubung ke internet: {exc}"}

    latest_tag = str(data.get("tag_name") or "").strip()
    download_url = ""
    asset_size = 0
    for asset in data.get("assets") or []:
        if asset.get("name") == ASSET_NAME:
            download_url = str(asset.get("browser_download_url") or "")
            asset_size = int(asset.get("size") or 0)
            break

    has_update = bool(latest_tag and download_url and is_newer_version(latest_tag, current_version))
    return {
        "ok": True,
        "repo": repo,
        "current_version": current_version,
        "latest_version": latest_tag.lstrip("vV") or current_version,
        "tag_name": latest_tag,
        "has_update": has_update,
        "download_url": download_url,
        "asset_size": asset_size,
        "release_notes": str(data.get("body") or "").strip(),
    }


def download_and_apply_update(download_url: str) -> dict:
    if not getattr(sys, "frozen", False):
        return {
            "ok": False,
            "error": "Auto-update hanya berjalan dari Timer.exe (bukan mode skrip Python).",
        }
    if not download_url:
        return {"ok": False, "error": "URL unduhan pembaruan kosong."}

    exe_path = Path(sys.executable).resolve()
    tmp_dir = Path(tempfile.mkdtemp(prefix="timer_upd_"))
    new_exe = tmp_dir / ASSET_NAME
    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": f"TimerDesktop/{APP_VERSION}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp, open(new_exe, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
    except Exception as exc:
        return {"ok": False, "error": f"Gagal mengunduh Timer.exe terbaru: {exc}"}

    if not new_exe.is_file() or new_exe.stat().st_size < 100_000:
        return {"ok": False, "error": "File pembaruan yang diunduh tidak valid."}

    bat_path = tmp_dir / "apply_update.bat"
    pid = os.getpid()
    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        f":waitloop\r\n"
        f"tasklist /FI \"PID eq {pid}\" 2>NUL | find /I \"{pid}\" >NUL\r\n"
        "if not errorlevel 1 (\r\n"
        "  timeout /t 1 /nobreak >NUL\r\n"
        "  goto waitloop\r\n"
        ")\r\n"
        f"copy /Y \"{new_exe}\" \"{exe_path}\" >NUL\r\n"
        f"start \"\" \"{exe_path}\"\r\n"
        f"rmdir /s /q \"{tmp_dir}\"\r\n"
    )
    bat_path.write_text(bat_content, encoding="utf-8")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen(
        ["cmd.exe", "/c", str(bat_path)],
        creationflags=creationflags,
        close_fds=True,
    )
    return {"ok": True, "restarting": True}
