"""Live frame buffer: keeps a recent, resized JPEG of the screen in memory.

When Live Watch is on, a background worker grabs the screen every interval
(default 1000 ms), shrinks it to at most 1600 px wide, and stores it as a JPEG.
If the downscaled pixels have not changed since the last grab, the previous
JPEG is reused instead of encoding again.

Ask for Help and GET /screenshot?prefer_cached=true can use the cached frame
when it is fresh, which skips the grab and encode entirely.

Live Watch is local-only: the worker only refreshes the cached screenshot in
memory. It never sends anything to the Grok Bot webhook. A help request is only
sent when the user asks for help (or another caller calls ask_for_help).
"""

from __future__ import annotations

import hashlib
import io
import threading
import time
from typing import Any, Callable

from grok_game_helper.capture import HELP_JPEG_QUALITY, HELP_MAX_WIDTH, CaptureError, resize_image

LIVE_MAX_WIDTH = HELP_MAX_WIDTH
# Cached frames are what Ask for Help sends when they are fresh, so they use
# the same quality as a fresh help screenshot.
LIVE_JPEG_QUALITY = HELP_JPEG_QUALITY
DEFAULT_INTERVAL_MS = 1000
MIN_INTERVAL_MS = 250
MAX_INTERVAL_MS = 10000
DEFAULT_MAX_AGE_MS = 1000


class FrameBuffer:
    def __init__(
        self,
        capturer: Any,
        title_provider: Callable[[], str] | None = None,
        game_detector: Callable[[str], dict[str, Any] | None] | None = None,
        *,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        max_width: int = LIVE_MAX_WIDTH,
        quality: int = LIVE_JPEG_QUALITY,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capturer = capturer
        self.title_provider = title_provider or (lambda: "")
        self.game_detector = game_detector or (lambda _title: None)
        self.interval_ms = self._clean_interval(interval_ms)
        self.max_width = max_width
        self.quality = quality
        self.clock = clock
        self._lock = threading.Lock()
        self._frame: dict[str, Any] | None = None
        self._enabled = False
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.captures = 0
        self.encodes = 0
        self.unchanged_skips = 0

    @staticmethod
    def _clean_interval(value: Any) -> int:
        try:
            interval = int(value)
        except (TypeError, ValueError):
            interval = DEFAULT_INTERVAL_MS
        return max(MIN_INTERVAL_MS, min(MAX_INTERVAL_MS, interval))

    # ------------------------------------------------------------ capture

    def _grab_raw_image(self):
        grab = getattr(self.capturer, "grab_image", None)
        if callable(grab):
            return grab("screen")
        # Test capturers only return encoded bytes.
        from PIL import Image

        data = self.capturer.capture_png()
        image = Image.open(io.BytesIO(data))
        image.load()
        return image.convert("RGB")

    def capture_now(self) -> dict[str, Any]:
        """Grab, resize, and (if changed) encode one frame, then cache it."""
        image = self._grab_raw_image()
        small = resize_image(image, self.max_width)
        if small.mode != "RGB":
            small = small.convert("RGB")
        digest = hashlib.blake2b(small.tobytes(), digest_size=16).hexdigest()
        title = ""
        try:
            title = self.title_provider() or ""
        except Exception:
            title = ""
        game = None
        try:
            game = self.game_detector(title)
        except Exception:
            game = None
        with self._lock:
            previous = self._frame
            self.captures += 1
            if previous is not None and previous["hash"] == digest:
                self.unchanged_skips += 1
                frame = dict(previous)
                frame["captured_at"] = self.clock()
                frame["active_window"] = title
                frame["detected_game"] = game
                # Keep the game from the last encode: the screenshot pixels did not change.
                frame.setdefault("captured_game", previous.get("captured_game", previous.get("detected_game")))
                frame["reused_encoding"] = True
                self._frame = frame
                return dict(frame)
        out = io.BytesIO()
        small.save(out, format="JPEG", quality=self.quality)
        frame = {
            "jpeg": out.getvalue(),
            "hash": digest,
            "captured_at": self.clock(),
            "width": small.width,
            "height": small.height,
            "active_window": title,
            "detected_game": game,
            "captured_game": game,
            "reused_encoding": False,
        }
        with self._lock:
            self.encodes += 1
            self._frame = frame
            return dict(frame)

    def get_fresh(self, max_age_ms: float = DEFAULT_MAX_AGE_MS) -> dict[str, Any] | None:
        """Return the cached frame if it is at most max_age_ms old."""
        with self._lock:
            frame = self._frame
            if frame is None:
                return None
            age_ms = (self.clock() - frame["captured_at"]) * 1000.0
            if age_ms > float(max_age_ms):
                return None
            result = dict(frame)
            result["age_ms"] = max(0.0, age_ms)
            return result

    def latest_metadata(self) -> dict[str, Any]:
        with self._lock:
            frame = self._frame
            enabled = self._enabled
            info: dict[str, Any] = {
                "ok": True,
                "live_enabled": enabled,
                "interval_ms": self.interval_ms,
                "has_frame": frame is not None,
                "captures": self.captures,
                "encodes": self.encodes,
                "unchanged_skips": self.unchanged_skips,
            }
            if frame is not None:
                info.update(
                    {
                        "age_ms": round(max(0.0, (self.clock() - frame["captured_at"]) * 1000.0), 1),
                        "width": frame["width"],
                        "height": frame["height"],
                        "active_window": frame["active_window"],
                        "detected_game": frame["detected_game"],
                        "bytes": len(frame["jpeg"]),
                        "format": "jpeg",
                    }
                )
            else:
                info.update(
                    {
                        "age_ms": None,
                        "width": None,
                        "height": None,
                        "active_window": "",
                        "detected_game": None,
                    }
                )
            return info

    # ------------------------------------------------------------ live loop

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_live(self, enabled: bool, interval_ms: int | None = None) -> dict[str, Any]:
        if interval_ms is not None:
            self.interval_ms = self._clean_interval(interval_ms)
        enabled = bool(enabled)
        with self._lock:
            self._enabled = enabled
        if enabled:
            self._ensure_thread()
            self._wake.set()
        return self.latest_metadata()

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="grok-helper-live-frames", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.enabled:
                self._wake.wait(0.5)
                self._wake.clear()
                continue
            try:
                self.capture_now()
            except (CaptureError, Exception):
                pass
            self._wake.wait(self.interval_ms / 1000.0)
            self._wake.clear()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._enabled = False
        self._wake.set()
        close = getattr(self.capturer, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
