"""Screenshot helpers using mss and Pillow."""

from __future__ import annotations

import base64
import io
import threading
from typing import Protocol

from grok_game_helper.windows_info import get_active_window_rect

JPEG_QUALITY = 80
# Ask for Help screenshots: a bit larger and higher quality than before
# (was 1280 px / quality 80) so small text, like MTG Arena cards in hand,
# stays readable, while still small enough to send quickly.
HELP_MAX_WIDTH = 1600
HELP_JPEG_QUALITY = 88


class CaptureError(RuntimeError):
    pass


class Capturer(Protocol):
    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        ...


def normalize_image_format(image_format: str | None) -> str:
    fmt = (image_format or "png").strip().lower()
    return "jpeg" if fmt in {"jpg", "jpeg"} else "png"


def media_type_for(image_format: str | None) -> str:
    return "image/jpeg" if normalize_image_format(image_format) == "jpeg" else "image/png"


def _check_max_width(max_width: int | None) -> None:
    if max_width is not None and max_width < 16:
        raise CaptureError("max_width must be at least 16.")


def resize_image(image, max_width: int | None):
    """Shrink a Pillow image so it is at most max_width pixels wide."""
    _check_max_width(max_width)
    if not max_width or image.width <= max_width:
        return image
    from PIL import Image

    ratio = max_width / float(image.width)
    new_size = (max_width, max(1, int(round(image.height * ratio))))
    return image.resize(new_size, Image.Resampling.LANCZOS)


def encode_image(
    image,
    image_format: str = "png",
    max_width: int | None = None,
    quality: int = JPEG_QUALITY,
) -> tuple[bytes, str]:
    """Resize (if needed) and encode a Pillow image exactly once."""
    image = resize_image(image, max_width)
    out = io.BytesIO()
    if normalize_image_format(image_format) == "jpeg":
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.save(out, format="JPEG", quality=quality)
        return out.getvalue(), "image/jpeg"
    image.save(out, format="PNG")
    return out.getvalue(), "image/png"


def _resize_png(png_bytes: bytes, max_width: int | None) -> bytes:
    """Resize PNG bytes. Kept for compatibility; capture no longer uses it."""
    if not max_width:
        return png_bytes
    _check_max_width(max_width)
    from PIL import Image

    image = Image.open(io.BytesIO(png_bytes))
    if image.width <= max_width:
        return png_bytes
    resized = resize_image(image, max_width)
    out = io.BytesIO()
    resized.save(out, format="PNG")
    return out.getvalue()


def png_to_jpeg(png_bytes: bytes, quality: int = 85) -> bytes:
    """Convert PNG bytes to JPEG. Kept for compatibility; capture no longer uses it."""
    from PIL import Image

    image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def to_base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class ScreenCapturer:
    """Capture the primary screen or the active window.

    The mss instance is created once and reused, which avoids the setup cost of
    opening a new screen-capture context for every screenshot. mss instances are
    tied to the thread that created them, so each thread gets its own instance
    and a lock keeps grabs from overlapping.
    """

    def __init__(self) -> None:
        self._local = threading.local()
        self._lock = threading.RLock()
        self.instances_created = 0

    def _sct(self):
        sct = getattr(self._local, "sct", None)
        if sct is None:
            import mss

            factory = getattr(mss, "MSS", None) or mss.mss
            sct = factory()
            self._local.sct = sct
            with self._lock:
                self.instances_created += 1
        return sct

    def close(self) -> None:
        sct = getattr(self._local, "sct", None)
        if sct is not None:
            try:
                sct.close()
            except Exception:
                pass
            self._local.sct = None

    def _grab_image(self, target: str):
        try:
            import mss  # noqa: F401
            from PIL import Image
        except ImportError as exc:
            raise CaptureError("Screenshot tools are not installed.") from exc

        target = (target or "screen").strip().lower()
        if target not in {"screen", "window"}:
            raise CaptureError("target must be screen or window.")

        with self._lock:
            sct = self._sct()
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
            return Image.frombytes("RGB", raw.size, raw.rgb)

    def grab_image(self, target: str = "screen"):
        """Return the raw grab as a Pillow RGB image, without encoding it."""
        return self._grab_image(target)

    def capture_image(
        self,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
        quality: int = JPEG_QUALITY,
    ) -> tuple[bytes, str]:
        """Grab the screen and encode it once, in the requested format."""
        image = self._grab_image(target)
        return encode_image(image, image_format=image_format, max_width=max_width, quality=quality)

    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        data, _media = self.capture_image(max_width=max_width, target=target, image_format="png")
        return data


class StaticCapturer:
    """Test double that returns a tiny generated image."""

    def __init__(self, width: int = 64, height: int = 48, color: tuple[int, int, int] = (40, 120, 200)) -> None:
        self.width = width
        self.height = height
        self.color = color
        self.calls: list[dict[str, object]] = []

    def capture_image(
        self,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
        quality: int = JPEG_QUALITY,
    ) -> tuple[bytes, str]:
        from PIL import Image

        self.calls.append({"max_width": max_width, "target": target, "image_format": image_format})
        image = Image.new("RGB", (self.width, self.height), self.color)
        return encode_image(image, image_format=image_format, max_width=max_width, quality=quality)

    def capture_png(self, max_width: int | None = None, target: str = "screen") -> bytes:
        data, _media = self.capture_image(max_width=max_width, target=target, image_format="png")
        return data
