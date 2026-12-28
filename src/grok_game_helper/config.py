"""Saved settings. Control Mode is never restored from disk."""

from __future__ import annotations

import json
import secrets
from copy import deepcopy
from pathlib import Path
from typing import Any

from grok_game_helper.paths import app_dir


APP_DIR_NAME = "data"
HUD_CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")
SETTINGS_FILE = "settings.json"

DEFAULTS: dict[str, Any] = {
    "webhook_url": "",
    "webhook_secret": "",
    "bridge_port": 8770,
    "bind_host": "127.0.0.1",
    "bridge_token": "",
    "overlay_timeout_sec": 15,
    "ask_before_acting": False,
    "tray_hint_shown": False,
    "hud_corner": "top-right",
    "live_interval_ms": 1000,
    "live_watch": False,
}


def project_root() -> Path:
    return app_dir()


def data_dir(root: Path | None = None) -> Path:
    path = (root or project_root()) / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path(root: Path | None = None) -> Path:
    return data_dir(root) / SETTINGS_FILE


def captures_dir(root: Path | None = None) -> Path:
    path = data_dir(root) / "captures"
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_token() -> str:
    return secrets.token_urlsafe(24)


def _clean_port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Port must be a number.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return port


def _clean_timeout(value: Any) -> float:
    try:
        timeout = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Tip time must be a number.") from exc
    if not 1 <= timeout <= 120:
        raise ValueError("Tip time must be between 1 and 120 seconds.")
    return timeout


def normalize_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    data = deepcopy(DEFAULTS)
    if raw:
        data.update({key: raw[key] for key in DEFAULTS if key in raw})
    data["webhook_url"] = str(data.get("webhook_url") or "").strip()
    data["webhook_secret"] = str(data.get("webhook_secret") or "")
    data["bind_host"] = str(data.get("bind_host") or "127.0.0.1").strip() or "127.0.0.1"
    data["bridge_port"] = _clean_port(data.get("bridge_port", 8770))
    data["overlay_timeout_sec"] = _clean_timeout(data.get("overlay_timeout_sec", 15))
    data["ask_before_acting"] = bool(data.get("ask_before_acting", False))
    data["tray_hint_shown"] = bool(data.get("tray_hint_shown", False))
    corner = str(data.get("hud_corner") or "top-right").strip().lower()
    data["hud_corner"] = corner if corner in HUD_CORNERS else "top-right"
    try:
        interval = int(data.get("live_interval_ms", 1000))
    except (TypeError, ValueError):
        interval = 1000
    data["live_interval_ms"] = max(250, min(10000, interval))
    data["live_watch"] = bool(data.get("live_watch", False))
    token = str(data.get("bridge_token") or "").strip()
    data["bridge_token"] = token or new_token()
    return data


def load_settings(root: Path | None = None) -> dict[str, Any]:
    path = settings_path(root)
    raw: dict[str, Any] | None = None
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, json.JSONDecodeError):
            raw = None
    settings = normalize_settings(raw)
    save_settings(settings, root)
    return settings


def save_settings(settings: dict[str, Any], root: Path | None = None) -> dict[str, Any]:
    cleaned = normalize_settings(settings)
    path = settings_path(root)
    path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    return cleaned
