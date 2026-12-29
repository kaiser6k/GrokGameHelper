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


REPLY_KEYS = ("reply", "tip", "overlay_text", "answer", "message")
MAX_REPLY_LEN = 1200
_GENERIC_MESSAGES = {
    "ok",
    "sent",
    "received",
    "success",
    "accepted",
    "workflow was started",
    "sent to grok bot.",
}


def extract_reply_text(response: Any) -> str:
    """Return a direct reply from the webhook response, if it contains one.

    Looks for reply, tip, overlay_text, answer, or message in a JSON object
    (also inside a nested "data" or "result" object). Plain-text responses are
    used when they are short. Generic acknowledgements are ignored.
    """
    try:
        content_type = str(response.headers.get("content-type", "")).lower()
    except Exception:
        content_type = ""
    data: Any = None
    try:
        data = response.json()
    except Exception:
        data = None
    text = _reply_from_json(data)
    if text:
        return text
    if data is None and "json" not in content_type:
        try:
            body = str(response.text or "").strip()
        except Exception:
            body = ""
        if body and len(body) <= MAX_REPLY_LEN and not body.startswith("<"):
            return body
    return ""


def _reply_from_json(data: Any) -> str:
    if isinstance(data, str):
        text = data.strip()
        return text[:MAX_REPLY_LEN] if text and text.lower() not in _GENERIC_MESSAGES else ""
    if isinstance(data, list) and data:
        return _reply_from_json(data[0])
    if not isinstance(data, dict):
        return ""
    for key in REPLY_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            text = value.strip()
            if key == "message" and text.lower() in _GENERIC_MESSAGES:
                continue
            return text[:MAX_REPLY_LEN]
        if isinstance(value, dict):
            nested = _reply_from_json(value)
            if nested:
                return nested
    for key in ("data", "result", "output"):
        nested = data.get(key)
        if isinstance(nested, (dict, list)):
            text = _reply_from_json(nested)
            if text:
                return text
    return ""


def build_help_payload(
    question: str,
    image_bytes: bytes,
    status: dict[str, Any],
    media_type: str = "image/jpeg",
    game_context: dict[str, Any] | None = None,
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
    if game_context:
        payload["game_context"] = game_context
    return payload


DEFAULT_HELP_TIMEOUT_SEC = 30.0


def _format_seconds(seconds: float) -> str:
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return str(seconds)
    if value.is_integer():
        return str(int(value))
    return f"{value:g}"


def describe_webhook_failure(
    exc: BaseException | None = None,
    status_code: int | None = None,
    timeout: float = DEFAULT_HELP_TIMEOUT_SEC,
) -> str:
    """Short, safe reason for a failed help request.

    Examples: "HTTP 502", "timed out after 30s", "connection failed".
    Never includes the webhook address or secret.
    """
    if status_code is not None:
        return f"HTTP {int(status_code)}"
    if exc is None:
        return "unknown error"
    try:
        import httpx
    except Exception:  # pragma: no cover - httpx is a required dependency
        httpx = None
    if isinstance(exc, TimeoutError) or (httpx is not None and isinstance(exc, httpx.TimeoutException)):
        return f"timed out after {_format_seconds(timeout)}s"
    if httpx is not None and isinstance(exc, httpx.ConnectError):
        return "connection failed"
    if httpx is not None and isinstance(exc, httpx.NetworkError):
        return "network error"
    if httpx is not None and isinstance(exc, httpx.HTTPError):
        return "network error"
    if isinstance(exc, OSError):
        return "network error"
    return type(exc).__name__


def send_help_request(
    *,
    webhook_url: str,
    webhook_secret: str,
    question: str,
    image_bytes: bytes | None = None,
    status: dict[str, Any],
    root: Path | None = None,
    timeout: float = DEFAULT_HELP_TIMEOUT_SEC,
    media_type: str = "image/jpeg",
    png_bytes: bytes | None = None,
    game_context: dict[str, Any] | None = None,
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

    payload = build_help_payload(clean_question, image_bytes, status, media_type, game_context)
    headers = {"Content-Type": "application/json"}
    if webhook_secret:
        headers["Authorization"] = f"Bearer {webhook_secret}"

    def _save_failure(reason: str) -> dict[str, Any]:
        path = save_capture_locally(image_bytes, clean_question, root, media_type=media_type)
        return {
            "ok": False,
            "sent": False,
            "saved": True,
            "path": str(path),
            "error": reason,
            "message": f"Could not reach Grok Bot ({reason}). The picture was saved on this PC.",
        }

    try:
        response = get_http_client().post(webhook_url.strip(), json=payload, headers=headers, timeout=timeout)
        if response.status_code >= 400:
            return _save_failure(describe_webhook_failure(status_code=response.status_code, timeout=timeout))
        reply = extract_reply_text(response)
        result: dict[str, Any] = {
            "ok": True,
            "sent": True,
            "saved": False,
            "message": "Sent to Grok Bot.",
        }
        if reply:
            result["reply"] = reply
        return result
    except Exception as exc:
        return _save_failure(describe_webhook_failure(exc, timeout=timeout))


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
