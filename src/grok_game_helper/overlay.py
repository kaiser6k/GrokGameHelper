"""In-memory overlay tips and highlights, independent of the drawing window."""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

from grok_game_helper.coords import (
    CoordError,
    ScreenSize,
    as_number,
    infer_normalized,
    resolve_point,
    to_pixel_span,
    to_pixel_x,
    to_pixel_y,
)


ALLOWED_HIGHLIGHTS = {"circle", "box", "arrow", "label"}
COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
NAMED_COLORS = {
    "yellow": "#FFD54A",
    "gold": "#FFC107",
    "red": "#E53935",
    "green": "#43A047",
    "blue": "#1E88E5",
    "white": "#FFFFFF",
    "orange": "#FB8C00",
    "pink": "#EC407A",
}
MAX_HIGHLIGHTS = 20
MAX_TIP_LEN = 220
MAX_LABEL_LEN = 40
MIN_DURATION = 0.5
MAX_DURATION = 60.0


class OverlayError(ValueError):
    pass


def normalize_color(value: Any) -> str:
    if value is None or value == "":
        return "#FFD54A"
    if not isinstance(value, str):
        raise OverlayError("color must be text.")
    color = value.strip()
    named = NAMED_COLORS.get(color.lower())
    if named:
        return named
    if COLOR_RE.match(color):
        return color.upper() if len(color) == 7 else color
    raise OverlayError("color must be a hex value like #FFD54A or a simple name.")


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    raise OverlayError("normalized must be true or false.")


def resolve_highlight(raw: Any, screen: ScreenSize) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise OverlayError("Each highlight must be an object.")
    kind = str(raw.get("type") or "").strip().lower()
    if kind not in ALLOWED_HIGHLIGHTS:
        raise OverlayError("Highlight type must be circle, box, arrow, or label.")

    color = normalize_color(raw.get("color"))
    explicit = _optional_bool(raw.get("normalized"))
    text = raw.get("text")
    if text is None:
        text = raw.get("label")
    if text is not None:
        if not isinstance(text, str):
            raise OverlayError("Highlight text must be words.")
        text = text.strip()
        if len(text) > MAX_LABEL_LEN:
            raise OverlayError("Highlight text is too long.")
    number = raw.get("number")
    if number is not None:
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 99:
            raise OverlayError("Callout number must be from 1 to 99.")

    try:
        if kind == "circle":
            x = raw.get("x")
            y = raw.get("y")
            radius = raw.get("radius", raw.get("r", 0.04))
            values = [as_number(x, "x"), as_number(y, "y"), as_number(radius, "radius")]
            normalized = infer_normalized(values, explicit)
            px, py, _ = resolve_point(x, y, screen, normalized)
            pr = to_pixel_span(radius, min(screen.width, screen.height), normalized, "radius")
            return {
                "type": "circle",
                "x": px,
                "y": py,
                "radius": pr,
                "color": color,
                "text": text or "",
                "number": number,
            }

        if kind == "box":
            x = raw.get("x")
            y = raw.get("y")
            width = raw.get("width", raw.get("w"))
            height = raw.get("height", raw.get("h"))
            if width is None or height is None:
                raise OverlayError("A box needs width and height.")
            values = [
                as_number(x, "x"),
                as_number(y, "y"),
                as_number(width, "width"),
                as_number(height, "height"),
            ]
            normalized = infer_normalized(values, explicit)
            px, py, _ = resolve_point(x, y, screen, normalized)
            pw = to_pixel_span(width, screen.width, normalized, "width")
            ph = to_pixel_span(height, screen.height, normalized, "height")
            if px + pw > screen.width:
                pw = screen.width - px
            if py + ph > screen.height:
                ph = screen.height - py
            return {
                "type": "box",
                "x": px,
                "y": py,
                "width": max(1, pw),
                "height": max(1, ph),
                "color": color,
                "text": text or "",
                "number": number,
            }

        if kind == "arrow":
            x = raw.get("x")
            y = raw.get("y")
            x2 = raw.get("x2", raw.get("to_x"))
            y2 = raw.get("y2", raw.get("to_y"))
            if x2 is None or y2 is None:
                raise OverlayError("An arrow needs a start and an end.")
            values = [
                as_number(x, "x"),
                as_number(y, "y"),
                as_number(x2, "x2"),
                as_number(y2, "y2"),
            ]
            normalized = infer_normalized(values, explicit)
            px, py, _ = resolve_point(x, y, screen, normalized)
            px2 = to_pixel_x(x2, screen, normalized)
            py2 = to_pixel_y(y2, screen, normalized)
            return {
                "type": "arrow",
                "x": px,
                "y": py,
                "x2": px2,
                "y2": py2,
                "color": color,
                "text": text or "",
                "number": number,
            }

        # label / numbered callout
        x = raw.get("x")
        y = raw.get("y")
        values = [as_number(x, "x"), as_number(y, "y")]
        normalized = infer_normalized(values, explicit)
        px, py, _ = resolve_point(x, y, screen, normalized)
        if not text and number is None:
            raise OverlayError("A label needs text or a number.")
        return {
            "type": "label",
            "x": px,
            "y": py,
            "color": color,
            "text": text or "",
            "number": number,
        }
    except CoordError as exc:
        raise OverlayError(str(exc)) from exc


class OverlayManager:
    def __init__(self, default_duration: float = 15.0) -> None:
        self._lock = threading.RLock()
        self.default_duration = default_duration
        self.tip = ""
        self.highlights: list[dict[str, Any]] = []
        self.expires_at: float | None = None
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._listeners.append(callback)

    def _notify(self) -> None:
        listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:
                pass

    def _expire_if_needed_unlocked(self) -> None:
        if self.expires_at is not None and time.time() >= self.expires_at:
            self.tip = ""
            self.highlights = []
            self.expires_at = None

    def show(
        self,
        tip: str | None,
        highlights: list[Any] | None,
        duration_sec: float | None,
        screen: ScreenSize,
    ) -> dict[str, Any]:
        clean_tip = ""
        if tip is not None:
            if not isinstance(tip, str):
                raise OverlayError("Tip must be words.")
            clean_tip = tip.strip()
            if len(clean_tip) > MAX_TIP_LEN:
                raise OverlayError("Tip is too long.")

        items = highlights or []
        if not isinstance(items, list):
            raise OverlayError("highlights must be a list.")
        if len(items) > MAX_HIGHLIGHTS:
            raise OverlayError("Too many highlights.")
        if not clean_tip and not items:
            raise OverlayError("Send a tip, a highlight, or both.")

        resolved = [resolve_highlight(item, screen) for item in items]
        duration = self.default_duration if duration_sec is None else float(duration_sec)
        if duration < MIN_DURATION or duration > MAX_DURATION:
            raise OverlayError("duration_sec must be between 0.5 and 60.")

        with self._lock:
            self.tip = clean_tip
            self.highlights = resolved
            self.expires_at = time.time() + duration
            snapshot = self._snapshot_unlocked()
        self._notify()
        return snapshot

    def clear(self) -> dict[str, Any]:
        with self._lock:
            self.tip = ""
            self.highlights = []
            self.expires_at = None
            snapshot = self._snapshot_unlocked()
        self._notify()
        return snapshot

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            before = (self.tip, tuple(self.highlights), self.expires_at)
            self._expire_if_needed_unlocked()
            snapshot = self._snapshot_unlocked()
            changed = before != (self.tip, tuple(self.highlights), self.expires_at)
        if changed:
            self._notify()
        return snapshot

    def _snapshot_unlocked(self) -> dict[str, Any]:
        remaining = None
        if self.expires_at is not None:
            remaining = max(0.0, self.expires_at - time.time())
        active = bool(self.tip or self.highlights)
        return {
            "active": active,
            "tip": self.tip,
            "highlights": list(self.highlights),
            "remaining_sec": remaining,
        }
