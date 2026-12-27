"""Send a help request to Grok Bot, or save it on this PC."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grok_game_helper.capture import to_base64
from grok_game_helper.config import captures_dir


def save_capture_locally(
    png_bytes: bytes,
    question: str,
    root: Path | None = None,
) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    folder = captures_dir(root)
    image_path = folder / f"help-{stamp}.png"
    note_path = folder / f"help-{stamp}.txt"
    image_path.write_bytes(png_bytes)
    note_path.write_text(question.strip() or "(no question typed)", encoding="utf-8")
    return image_path


def send_help_request(
    *,
    webhook_url: str,
    webhook_secret: str,
    question: str,
    png_bytes: bytes,
    status: dict[str, Any],
    root: Path | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    clean_question = (question or "").strip() or "Please look at my game and help me."
    if not webhook_url.strip():
        path = save_capture_locally(png_bytes, clean_question, root)
        return {
            "ok": True,
            "sent": False,
            "saved": True,
            "path": str(path),
            "message": f"Saved on this PC: {path.name}",
        }

    payload = {
        "source": "grok-game-helper",
        "question": clean_question,
        "screenshot_png_base64": to_base64(png_bytes),
        "status": status,
    }
    headers = {"Content-Type": "application/json"}
    if webhook_secret:
        headers["Authorization"] = f"Bearer {webhook_secret}"

    try:
        import httpx

        response = httpx.post(webhook_url.strip(), json=payload, headers=headers, timeout=timeout)
        if response.status_code >= 400:
            path = save_capture_locally(png_bytes, clean_question, root)
            return {
                "ok": False,
                "sent": False,
                "saved": True,
                "path": str(path),
                "message": "Could not reach Grok Bot. The picture was saved on this PC.",
            }
        return {
            "ok": True,
            "sent": True,
            "saved": False,
            "message": "Sent to Grok Bot.",
        }
    except Exception:
        path = save_capture_locally(png_bytes, clean_question, root)
        return {
            "ok": False,
            "sent": False,
            "saved": True,
            "path": str(path),
            "message": "Could not reach Grok Bot. The picture was saved on this PC.",
        }


def test_webhook(webhook_url: str, webhook_secret: str, timeout: float = 8.0) -> dict[str, Any]:
    if not webhook_url.strip():
        return {"ok": True, "message": "No Grok Bot address is saved yet."}
    headers = {"Content-Type": "application/json"}
    if webhook_secret:
        headers["Authorization"] = f"Bearer {webhook_secret}"
    try:
        import httpx

        response = httpx.post(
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
