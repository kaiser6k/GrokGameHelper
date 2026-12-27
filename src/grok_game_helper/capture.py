"""Screenshot helpers using mss and Pillow."""

from __future__ import annotations

import base64
import io
from typing import Protocol

from grok_game_helper.windows_info import get_active_window_rect


class CaptureError(RuntimeError):
    pass


class Capturer(Protocol):
    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        ...


def _resize_png(png_bytes: bytes, max_width: int | None) -> bytes:
    if not max_width:
        return png_bytes
    if max_width < 16:
        raise CaptureError("max_width must be at least 16.")
    from PIL import Image

    image = Image.open(io.BytesIO(png_bytes))
    if image.width <= max_width:
        return png_bytes
    ratio = max_width / float(image.width)
    new_size = (max_width, max(1, int(round(image.height * ratio))))
    resized = image.resize(new_size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    resized.save(out, format="PNG")
    return out.getvalue()


def png_to_jpeg(png_bytes: bytes, quality: int = 85) -> bytes:
    from PIL import Image

    image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def to_base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class ScreenCapturer:
    """Capture the primary screen or the active window."""

    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        try:
            import mss
            from PIL import Image
        except ImportError as exc:
            raise CaptureError("Screenshot tools are not installed.") from exc

        target = (target or "screen").strip().lower()
        if target not in {"screen", "window"}:
            raise CaptureError("target must be screen or window.")

        with mss.mss() as sct:
            if target == "window":
                rect = get_active_window_rect()
                if rect:
                    left, top, width, height = rect
                    monitor = {"left": left, "top": top, "width": width, "height": height}
                else:
                    monitor = sct.monitors[1]
            else:
                monitor = sct.monitors[1]
            raw = sct.grab(monitor)
            image = Image.frombytes("RGB", raw.size, raw.rgb)
            out = io.BytesIO()
            image.save(out, format="PNG")
            return _resize_png(out.getvalue(), max_width)


class StaticCapturer:
    """Test double that returns a tiny generated PNG."""

    def __init__(self, width: int = 64, height: int = 48, color: tuple[int, int, int] = (40, 120, 200)) -> None:
        self.width = width
        self.height = height
        self.color = color
        self.calls: list[dict[str, object]] = []

    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        from PIL import Image

        self.calls.append({"max_width": max_width, "target": target})
        image = Image.new("RGB", (self.width, self.height), self.color)
        out = io.BytesIO()
        image.save(out, format="PNG")
        return _resize_png(out.getvalue(), max_width)
