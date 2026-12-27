"""Find files both from source and from a frozen GrokGameHelper.exe."""

from __future__ import annotations

import sys
from pathlib import Path


ICON_NAME = "grok_game_helper.ico"
ASSET_DIR = "assets"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def app_dir() -> Path:
    """Writable folder for settings and captures."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return source_root()


def resource_root() -> Path:
    """Folder that holds bundled files such as the app icon."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return source_root()


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def icon_candidates() -> list[Path]:
    names = (ASSET_DIR, ICON_NAME)
    candidates = [
        resource_path(*names),
        app_dir().joinpath(*names),
        source_root().joinpath(*names),
    ]
    unique: list[Path] = []
    for path in candidates:
        if path not in unique:
            unique.append(path)
    return unique


def resolve_icon_path() -> Path | None:
    for path in icon_candidates():
        if path.is_file():
            return path
    return None
