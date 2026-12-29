"""Wires settings, safety state, overlay, screenshots, and actions together."""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Any, Callable

from grok_game_helper.actions import ActionError, ActionRunner
from grok_game_helper.capture import (
    HELP_JPEG_QUALITY,
    HELP_MAX_WIDTH,
    Capturer,
    ScreenCapturer,
    encode_image,
    normalize_image_format,
    to_base64,
)
from grok_game_helper.config import load_settings, save_settings
from grok_game_helper.coords import ScreenSize
from grok_game_helper.frame_buffer import DEFAULT_MAX_AGE_MS, FrameBuffer
from grok_game_helper.games import card_summary, detect_game, get_card_index, get_foreground_process_name
from grok_game_helper.hud import HudModel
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
        self.process_provider: Callable[[], str] = get_foreground_process_name
        self.hud = HudModel(str(self.settings.get("hud_corner", "top-right")))
        self.frames = FrameBuffer(
            self.capturer,
            self.title_provider,
            self.detect_game_for_title,
            interval_ms=int(self.settings.get("live_interval_ms", 1000)),
        )
        if bool(self.settings.get("live_watch", False)):
            self.set_live(True)
        # Always start safe, even if a previous session ended in Control Mode.
        self.state.disable_control()
        self.state.emergency_stop = False
        self.state.cancel_event.clear()
        self.state.mode = MODE_COACH
        # Single-flight guard: only one help request may be in flight at a time.
        self._help_lock = threading.Lock()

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
            "detected_game": self.detected_game(),
            "live": self.frames.latest_metadata() if hasattr(self, "frames") else None,
            "hud": self.hud.snapshot() if hasattr(self, "hud") else None,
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

    def detect_game_for_title(self, title: str) -> dict[str, Any] | None:
        process = ""
        try:
            process = self.process_provider() or ""
        except Exception:
            process = ""
        return detect_game(title, process)

    def detected_game(self) -> dict[str, Any] | None:
        try:
            title = self.title_provider() or ""
        except Exception:
            title = ""
        return self.detect_game_for_title(title)

    def cached_frame(self, max_age_ms: float = DEFAULT_MAX_AGE_MS) -> dict[str, Any] | None:
        return self.frames.get_fresh(max_age_ms)

    def capture_image(
        self,
        *,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
        prefer_cached: bool = False,
        max_age_ms: float | None = None,
        quality: int | None = None,
    ) -> tuple[bytes, str]:
        if prefer_cached or max_age_ms is not None:
            cached = self._cached_jpeg_for(max_width=max_width, target=target, max_age_ms=max_age_ms)
            if cached is not None:
                return cached, "image/jpeg"
        fmt = normalize_image_format(image_format)
        # Capturers that can encode directly do it in one pass from the raw grab.
        direct = getattr(self.capturer, "capture_image", None)
        if callable(direct):
            if quality is None:
                return direct(max_width=max_width, target=target, image_format=fmt)
            try:
                return direct(max_width=max_width, target=target, image_format=fmt, quality=quality)
            except TypeError:
                # Older capturers do not accept a quality argument.
                return direct(max_width=max_width, target=target, image_format=fmt)
        # Older capturers only return PNG bytes; decode once and encode the result.
        from PIL import Image

        png = self.capturer.capture_png(max_width=None, target=target)
        image = Image.open(io.BytesIO(png))
        image.load()
        if quality is None:
            return encode_image(image, image_format=fmt, max_width=max_width)
        return encode_image(image, image_format=fmt, max_width=max_width, quality=quality)

    def _cached_jpeg_for(
        self,
        *,
        max_width: int | None,
        target: str,
        max_age_ms: float | None,
    ) -> bytes | None:
        if (target or "screen").strip().lower() != "screen":
            return None
        age = DEFAULT_MAX_AGE_MS if max_age_ms is None else float(max_age_ms)
        frame = self.frames.get_fresh(age)
        if frame is None:
            return None
        if max_width is not None and int(max_width) < int(frame["width"]):
            return None
        return frame["jpeg"]

    def capture_json(
        self,
        *,
        max_width: int | None = None,
        target: str = "screen",
        image_format: str = "png",
        prefer_cached: bool = False,
        max_age_ms: float | None = None,
    ) -> dict[str, Any]:
        data, media = self.capture_image(
            max_width=max_width,
            target=target,
            image_format=image_format,
            prefer_cached=prefer_cached,
            max_age_ms=max_age_ms,
        )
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
        tip = snapshot.get("tip") or ""
        if tip and hasattr(self, "hud"):
            self.hud.reply(str(tip), source="overlay")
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

    def capture_help_snapshot(self, *, use_cache: bool = True) -> dict[str, Any]:
        """Grab a small JPEG of the screen and the status (including the active window title).

        Uses the live frame buffer when it has a frame less than 1 second old.
        Call this before showing any helper window so the window cannot cover the
        game or become the active window.
        """
        data: bytes | None = None
        media = "image/jpeg"
        cached = False
        frame: dict[str, Any] | None = None
        if use_cache:
            frame = self.frames.get_fresh(DEFAULT_MAX_AGE_MS)
            if frame is not None:
                data = frame["jpeg"]
                cached = True
        if data is None:
            data, media = self.capture_image(
                max_width=HELP_MAX_WIDTH,
                target="screen",
                image_format="jpeg",
                quality=HELP_JPEG_QUALITY,
            )
        status = self.status_payload()
        game_context = self.game_context_for("", status)
        if game_context is None and frame is not None:
            # Use the metadata of the frame actually sent, not a later cache update.
            game_context = self._game_context_from_frame("", status, frame)
        snapshot: dict[str, Any] = {
            "image_bytes": data,
            "media_type": media,
            "status": status,
            "cached": cached,
            "game_context": game_context,
        }
        if frame is not None:
            snapshot["cached_frame"] = {
                "detected_game": frame.get("detected_game"),
                "captured_game": frame.get("captured_game", frame.get("detected_game")),
                "active_window": frame.get("active_window") or "",
            }
        return snapshot

    def _game_context_from_frame(
        self,
        question: str,
        status: dict[str, Any],
        frame: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Use the game stored with a specific cached frame."""
        game = None
        if isinstance(frame, dict):
            captured = frame.get("captured_game")
            detected = frame.get("detected_game")
            if isinstance(captured, dict):
                game = captured
            elif isinstance(detected, dict):
                game = detected
        if not isinstance(game, dict) or game.get("id") != "mtga":
            return None
        merged = dict(status or {})
        merged["detected_game"] = game
        merged["active_window_title"] = str(frame.get("active_window") or merged.get("active_window_title") or "")
        return self.game_context_for(question, merged)

    def _game_context_for_help(self, question: str, snapshot: dict[str, Any]) -> dict[str, Any] | None:
        """Attach MTG Arena cards named in the real question.

        The screenshot is often taken before the helper window or HUD takes
        focus. Snapshot context is built with an empty question, so a fallback
        must rebuild cards from the question the user actually asked.
        """
        status = snapshot.get("status") if isinstance(snapshot.get("status"), dict) else {}
        context = self.game_context_for(question, status)
        if context is not None:
            return context

        saved = snapshot.get("game_context")
        if isinstance(saved, dict) and saved.get("game") == "mtga":
            merged = dict(status)
            merged["detected_game"] = {
                "id": "mtga",
                "name": saved.get("game_name") or "",
                "label": "MTGA",
            }
            rebuilt = self.game_context_for(question, merged)
            if rebuilt is not None:
                return rebuilt

        cached_frame = snapshot.get("cached_frame")
        if isinstance(cached_frame, dict):
            return self._game_context_from_frame(question, status, cached_frame)
        return None

    def game_context_for(self, question: str, status: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """When MTG Arena is active, attach summaries of cards named in the question."""
        status = status or {}
        title = str(status.get("active_window_title") or "")
        if not title:
            try:
                title = self.title_provider() or ""
            except Exception:
                title = ""
        game = status.get("detected_game") if isinstance(status.get("detected_game"), dict) else None
        if game is None:
            game = self.detect_game_for_title(title)
        if not game or game.get("id") != "mtga":
            return None
        index = get_card_index(self.root)
        mentions = index.find_mentions(question) if question else []
        return {
            "game": game.get("id"),
            "game_name": game.get("name"),
            "card_database_count": len(index),
            "cards": [card_summary(card) for card in mentions],
        }

    def ask_for_help(self, question: str, snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send one help request. A second call while one is still waiting returns
        right away with ok=False and busy=True, and does not contact the webhook."""
        if not self._help_lock.acquire(blocking=False):
            return {
                "ok": False,
                "busy": True,
                "sent": False,
                "saved": False,
                "message": "Already waiting on Grok Bot. Please wait for the current reply.",
            }
        try:
            return self._ask_for_help_locked(question, snapshot)
        finally:
            self._help_lock.release()

    def _ask_for_help_locked(self, question: str, snapshot: dict[str, Any] | None) -> dict[str, Any]:
        if snapshot is None:
            snapshot = self.capture_help_snapshot()
        status = snapshot["status"]
        game_context = self._game_context_for_help(question, snapshot)
        if hasattr(self, "hud"):
            self.hud.thinking(question)
        result = send_help_request(
            webhook_url=str(self.settings.get("webhook_url") or ""),
            webhook_secret=str(self.settings.get("webhook_secret") or ""),
            question=question,
            image_bytes=snapshot["image_bytes"],
            media_type=str(snapshot.get("media_type") or "image/jpeg"),
            status=status,
            root=self.root,
            game_context=game_context,
        )
        self.state.set_help_message(result["message"])
        if hasattr(self, "hud"):
            if result.get("reply"):
                self.hud.reply(str(result["reply"]), source="webhook")
            elif not result.get("sent"):
                self.hud.failed(str(result.get("message") or "Could not send."))
            else:
                # Sent, waiting for Grok Bot to post a tip to /overlay.
                pass
        return result

    def set_live(self, enabled: bool, interval_ms: int | None = None) -> dict[str, Any]:
        info = self.frames.set_live(enabled, interval_ms)
        self.hud.set_live(bool(enabled))
        self.settings["live_watch"] = bool(enabled)
        if interval_ms is not None:
            self.settings["live_interval_ms"] = self.frames.interval_ms
        return info

    def toggle_live(self) -> dict[str, Any]:
        return self.set_live(not self.frames.enabled)

    def search_mtga_cards(self, query: str, limit: int = 10) -> dict[str, Any]:
        index = get_card_index(self.root)
        results = index.search(query, limit) if query else []
        return {
            "ok": True,
            "game": "mtga",
            "query": query,
            "count": len(results),
            "database_count": len(index),
            "cards": [card_summary(card) for card in results],
        }

    def shutdown(self) -> None:
        try:
            self.frames.stop()
        except Exception:
            pass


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
