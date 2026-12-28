"""Send a help request to Grok Bot, or save it on this PC."""

from __future__ import annotations

import atexit
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grok_game_helper.capture import to_base64
from grok_game_helper.config import captures_dir

_client_lock = threading.Lock()
_client: Any = None


def get_http_client() -> Any:
    """Return the shared httpx.Client, creating it on first use.

    Reusing one client keeps the connection to the webhook open between help
    requests, so later requests skip a new connection and TLS handshake.
    httpx.Client is safe to share between threads.
    """
    global _client
    import httpx

    with _client_lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client()
        return _client


def close_http_client() -> None:
    """Close the shared client, if one was created."""
    global _client
    with _client_lock:
        client = _client
        _client = None
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


atexit.register(close_http_client)


def _extension_for(media_type: str) -> str:
    return "jpg" if "jpeg" in (media_type or "").lower() or "jpg" in (media_type or "").lower() else "png"


def save_capture_locally(
    image_bytes: bytes | None = None,
    question: str = "",
    root: Path | None = None,
    *,
    media_type: str = "image/jpeg",
    png_bytes: bytes | None = None,
) -> Path:
    if image_bytes is None:
        image_bytes = png_bytes or b""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    folder = captures_dir(root)
    image_path = folder / f"help-{stamp}.{_extension_for(media_type)}"
    note_path = folder / f"help-{stamp}.txt"
    image_path.write_bytes(image_bytes)
    note_path.write_text(question.strip() or "(no question typed)", encoding="utf-8")
    return image_path


def build_help_payload(
    question: str,
    image_bytes: bytes,
    status: dict[str, Any],
    media_type: str = "image/jpeg",
) -> dict[str, Any]:
    """Build the JSON body sent to the Grok Bot webhook.

    The screenshot is a resized JPEG. It is sent as:
    - screenshot_base64: base64 image data (the field to read)
    - screenshot_mime_type: "image/jpeg"
    - screenshot_jpeg_base64: the same base64 data, named by format
    - screenshot_png_base64: legacy field name kept for older receivers. It now
      holds the same JPEG data, so receivers should check screenshot_mime_type
      or the image's own header instead of assuming PNG.
    """
    encoded = to_base64(image_bytes)
    media = media_type or "image/jpeg"
    payload: dict[str, Any] = {
        "source": "grok-game-helper",
        "question": question,
        "screenshot_base64": encoded,
        "screenshot_mime_type": media,
        "status": status,
    }
    if "jpeg" in media:
        payload["screenshot_jpeg_base64"] = encoded
    payload["screenshot_png_base64"] = encoded
    return payload


def send_help_request(
    *,
    webhook_url: str,
    webhook_secret: str,
    question: str,
    image_bytes: bytes | None = None,
    status: dict[str, Any],
    root: Path | None = None,
    timeout: float = 20.0,
    media_type: str = "image/jpeg",
    png_bytes: bytes | None = None,
) -> dict[str, Any]:
    if image_bytes is None:
        image_bytes = png_bytes or b""
        if png_bytes is not None and media_type == "image/jpeg":
            media_type = "image/png"
    clean_question = (question or "").strip() or "Please look at my game and help me."
    if not webhook_url.strip():
        path = save_capture_locally(image_bytes, clean_question, root, media_type=media_type)
        return {
            "ok": True,
            "sent": False,
            "saved": True,
            "path": str(path),
            "message": f"Saved on this PC: {path.name}",
        }

    payload = build_help_payload(clean_question, image_bytes, status, media_type)
    headers = {"Content-Type": "application/json"}
    if webhook_secret:
        headers["Authorization"] = f"Bearer {webhook_secret}"

    def _save_failure() -> dict[str, Any]:
        path = save_capture_locally(image_bytes, clean_question, root, media_type=media_type)
        return {
            "ok": False,
            "sent": False,
            "saved": True,
            "path": str(path),
            "message": "Could not reach Grok Bot. The picture was saved on this PC.",
        }

    try:
        response = get_http_client().post(webhook_url.strip(), json=payload, headers=headers, timeout=timeout)
        if response.status_code >= 400:
            return _save_failure()
        return {
            "ok": True,
            "sent": True,
            "saved": False,
            "message": "Sent to Grok Bot.",
        }
    except Exception:
        return _save_failure()


def test_webhook(webhook_url: str, webhook_secret: str, timeout: float = 8.0) -> dict[str, Any]:
    if not webhook_url.strip():
        return {"ok": True, "message": "No Grok Bot address is saved yet."}
    headers = {"Content-Type": "application/json"}
    if webhook_secret:
        headers["Authorization"] = f"Bearer {webhook_secret}"
    try:
        response = get_http_client().post(
            webhook_url.strip(),
            json={"source": "grok-game-helper", "ping": True},
            headers=headers,
            timeout=timeout,
        )
        if response.status_code >= 400:
            return {"ok": False, "message": "Grok Bot answered, but the address or secret may be wrong."}
        return {"ok": True, "message": "Grok Bot address is reachable."}
    except Exception:
        return {"ok": False, "message": "Could not reach that Grok Bot address."}
