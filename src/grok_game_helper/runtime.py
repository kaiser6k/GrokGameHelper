"""Wires settings, safety state, overlay, screenshots, and actions together."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Callable

from grok_game_helper.actions import ActionError, ActionRunner
from grok_game_helper.capture import (
    HELP_MAX_WIDTH,
    Capturer,
    ScreenCapturer,
    encode_image,
    normalize_image_format,
    to_base64,
)
from grok_game_helper.config import load_settings, save_settings
from grok_game_helper.coords import ScreenSize
from grok_game_helper.input_backend import InputBackend, create_input_backend
from grok_game_helper.overlay import OverlayError, OverlayManager
from grok_game_helper.state import AppState, MODE_COACH
from grok_game_helper.webhook import send_help_request
from grok_game_helper.windows_info import ScreenProvider, TitleProvider, get_active_window_title, get_screen_size


class HelperRuntime:
    def __init__(
        self,
        *,
        settings: dict[str, Any] | None = None,
        root: Path | None = None,
        capturer: Capturer | None = None,
        input_backend: InputBackend | None = None,
        screen_provider: ScreenProvider | None = None,
        title_provider: TitleProvider | None = None,
        persist: bool = True,
    ) -> None:
        self.root = root
        self.persist = persist
        self.settings = settings or (load_settings(root) if persist else None)
        if self.settings is None:
            from grok_game_helper.config import normalize_settings

            self.settings = normalize_settings({"bridge_token": "test-token"})
        self.state = AppState()
        self.state.set_ask_before_acting(bool(self.settings.get("ask_before_acting")))
        self.overlay = OverlayManager(float(self.settings.get("overlay_timeout_sec", 15)))
        self.capturer = capturer or ScreenCapturer()
        self.input_backend = input_backend or create_input_backend()
        self.screen_provider = screen_provider or get_screen_size
        self.title_provider = title_provider or get_active_window_title
        self.actions = ActionRunner(self.state, self.input_backend, self.screen_provider)
        # Always start safe, even if a previous session ended in Control Mode.
        self.state.disable_control()
        self.state.emergency_stop = False
        self.state.cancel_event.clear()
        self.state.mode = MODE_COACH

    @property
    def token(self) -> str:
        return str(self.settings["bridge_token"])

    def screen(self) -> ScreenSize:
        return self.screen_provider()

    def status_payload(self) -> dict[str, Any]:
        screen = self.screen()
        overlay = self.overlay.snapshot()
        snap = self.state.snapshot()
        return {
            "ok": True,
            "app": "Grok Game Helper",
            "mode": snap["mode"],
            "mode_label": snap["mode_label"],
            "emergency_stop": snap["emergency_stop"],
            "ask_before_acting": snap["ask_before_acting"],
            "action_running": snap["action_running"],
            "waiting_for_confirmation": snap["waiting_for_confirmation"],
            "active_window_title": self.title_provider(),
            "screen": {"width": screen.width, "height": screen.height},
            "overlay_active": overlay["active"],
            "overlay": overlay,
            "bridge": {
                "host": self.settings["bind_host"],
                "port": self.settings["bridge_port"],
                "running": snap["bridge_running"],
                "message": snap["bridge_message"],
            },
        }

    def capture_image(
        self,
        *,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
    ) -> tuple[bytes, str]:
        fmt = normalize_image_format(image_format)
        # Capturers that can encode directly do it in one pass from the raw grab.
        direct = getattr(self.capturer, "capture_image", None)
        if callable(direct):
            return direct(max_width=max_width, target=target, image_format=fmt)
        # Older capturers only return PNG bytes; decode once and encode the result.
        from PIL import Image

        png = self.capturer.capture_png(max_width=None, target=target)
        image = Image.open(io.BytesIO(png))
        image.load()
        return encode_image(image, image_format=fmt, max_width=max_width)

    def capture_json(
        self,
        *,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
    ) -> dict[str, Any]:
        data, media = self.capture_image(max_width=max_width, target=target, image_format=image_format)
        screen = self.screen()
        return {
            "ok": True,
            "format": "jpeg" if "jpeg" in media else "png",
            "media_type": media,
            "image_base64": to_base64(data),
            "screen": {"width": screen.width, "height": screen.height},
            "active_window_title": self.title_provider(),
        }

    def show_overlay(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            snapshot = self.overlay.show(
                tip=body.get("tip") or body.get("banner") or body.get("message"),
                highlights=body.get("highlights") or body.get("items"),
                duration_sec=body.get("duration_sec"),
                screen=self.screen(),
            )
        except OverlayError:
            raise
        return {"ok": True, "overlay": snapshot}

    def clear_overlay(self) -> dict[str, Any]:
        return {"ok": True, "overlay": self.overlay.clear()}

    def run_actions(self, body: dict[str, Any] | list[Any]) -> dict[str, Any]:
        if isinstance(body, list):
            actions = body
        elif isinstance(body, dict):
            actions = body.get("actions")
        else:
            raise ActionError("Send a list of actions.")
        return self.actions.run(actions)

    def confirm_actions(self) -> dict[str, Any]:
        return self.actions.confirm_pending()

    def cancel_pending_actions(self) -> dict[str, Any]:
        return self.actions.cancel_pending()

    def emergency_stop(self) -> dict[str, Any]:
        self.state.trigger_emergency_stop()
        self.overlay.clear()
        return {
            "ok": True,
            "mode": MODE_COACH,
            "emergency_stop": True,
            "message": "Stopped. Coach Only mode is on.",
        }

    def enable_control(self) -> None:
        self.state.enable_control()

    def disable_control(self) -> None:
        self.state.disable_control()
        self.state.cancel_event.clear()

    def set_ask_before_acting(self, enabled: bool) -> None:
        self.state.set_ask_before_acting(enabled)
        self.settings["ask_before_acting"] = bool(enabled)
        if self.persist:
            save_settings(self.settings, self.root)

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        merged = dict(self.settings)
        merged.update(updates)
        if self.persist:
            self.settings = save_settings(merged, self.root)
        else:
            from grok_game_helper.config import normalize_settings

            self.settings = normalize_settings(merged)
        self.overlay.default_duration = float(self.settings["overlay_timeout_sec"])
        self.state.set_ask_before_acting(bool(self.settings["ask_before_acting"]))
        return self.settings

    def capture_help_snapshot(self) -> dict[str, Any]:
        """Grab a small JPEG of the screen and the status (including the active window title).

        Call this before showing the helper window so the window cannot cover the
        game or become the active window.
        """
        data, media = self.capture_image(
            max_width=HELP_MAX_WIDTH,
            target="screen",
            image_format="jpeg",
        )
        return {"image_bytes": data, "media_type": media, "status": self.status_payload()}

    def ask_for_help(self, question: str, snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        if snapshot is None:
            snapshot = self.capture_help_snapshot()
        result = send_help_request(
            webhook_url=str(self.settings.get("webhook_url") or ""),
            webhook_secret=str(self.settings.get("webhook_secret") or ""),
            question=question,
            image_bytes=snapshot["image_bytes"],
            media_type=str(snapshot.get("media_type") or "image/jpeg"),
            status=snapshot["status"],
            root=self.root,
        )
        self.state.set_help_message(result["message"])
        return result


def create_test_runtime(
    *,
    token: str = "test-token",
    screen: ScreenSize | None = None,
    title: str = "Test Game",
    capturer: Capturer | None = None,
    input_backend: InputBackend | None = None,
    root: Path | None = None,
) -> HelperRuntime:
    from grok_game_helper.capture import StaticCapturer
    from grok_game_helper.config import normalize_settings
    from grok_game_helper.input_backend import RecordingInputBackend

    size = screen or ScreenSize(1920, 1080)
    settings = normalize_settings(
        {
            "bridge_token": token,
            "bridge_port": 8770,
            "bind_host": "127.0.0.1",
            "overlay_timeout_sec": 15,
            "ask_before_acting": False,
        }
    )
    return HelperRuntime(
        settings=settings,
        root=root,
        capturer=capturer or StaticCapturer(),
        input_backend=input_backend or RecordingInputBackend(),
        screen_provider=lambda: size,
        title_provider=lambda: title,
        persist=False,
    )
