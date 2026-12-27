"""Bounded single-player input sequences with emergency-stop checks."""

from __future__ import annotations

import time
from typing import Any, Callable

from grok_game_helper.coords import CoordError, ScreenSize, resolve_point
from grok_game_helper.input_backend import InputBackend
from grok_game_helper.state import AppState, MODE_COACH


ALLOWED_ACTIONS = {
    "move",
    "click",
    "double_click",
    "right_click",
    "drag",
    "scroll",
    "key_press",
    "hotkey",
    "type_text",
    "wait",
}
MAX_ACTIONS = 25
MAX_WAIT_SEC = 5.0
MAX_TOTAL_WAIT_SEC = 20.0
MAX_TEXT_LEN = 400
MAX_SCROLL = 20
STEP_PAUSE_SEC = 0.04
MAX_KEYS = 4
BLOCKED_HOTKEYS = {
    frozenset({"ctrl", "alt", "delete"}),
    frozenset({"ctrl", "alt", "del"}),
    frozenset({"control", "alt", "delete"}),
}


class ActionError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class RateLimiter:
    def __init__(self, max_calls: int = 20, per_seconds: float = 60.0) -> None:
        self.max_calls = max_calls
        self.per_seconds = per_seconds
        self._times: list[float] = []

    def check(self) -> None:
        now = time.time()
        self._times = [stamp for stamp in self._times if now - stamp < self.per_seconds]
        if len(self._times) >= self.max_calls:
            raise ActionError("Please wait a moment before sending more actions.", 429)
        self._times.append(now)


def _need_point(raw: dict[str, Any], screen: ScreenSize) -> tuple[int, int]:
    if "x" not in raw or "y" not in raw:
        raise ActionError("This action needs x and y.")
    try:
        x, y, _ = resolve_point(raw.get("x"), raw.get("y"), screen, raw.get("normalized"))
    except CoordError as exc:
        raise ActionError(str(exc)) from exc
    return x, y


def _optional_point(raw: dict[str, Any], screen: ScreenSize) -> tuple[int, int] | None:
    if "x" not in raw and "y" not in raw:
        return None
    return _need_point(raw, screen)


def _clean_key(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ActionError("A key name is required.")
    key = value.strip()
    if len(key) > 20:
        raise ActionError("Key name is too long.")
    return key


def validate_actions(raw_actions: Any, screen: ScreenSize) -> list[dict[str, Any]]:
    if not isinstance(raw_actions, list) or not raw_actions:
        raise ActionError("Send a list of actions.")
    if len(raw_actions) > MAX_ACTIONS:
        raise ActionError(f"Please send at most {MAX_ACTIONS} actions at a time.")

    cleaned: list[dict[str, Any]] = []
    total_wait = 0.0
    for raw in raw_actions:
        if not isinstance(raw, dict):
            raise ActionError("Each action must be an object.")
        kind = str(raw.get("type") or "").strip().lower()
        if kind not in ALLOWED_ACTIONS:
            raise ActionError("Unknown action type.")

        item: dict[str, Any] = {"type": kind}

        if kind in {"move", "click", "double_click", "right_click"}:
            point = _optional_point(raw, screen) if kind != "move" else _need_point(raw, screen)
            if point:
                item["x"], item["y"] = point
        elif kind == "drag":
            if "x" not in raw or "y" not in raw or "x2" not in raw or "y2" not in raw:
                raise ActionError("A drag needs a start and an end.")
            try:
                x, y, normalized = resolve_point(raw.get("x"), raw.get("y"), screen, raw.get("normalized"))
                x2, y2, _ = resolve_point(raw.get("x2"), raw.get("y2"), screen, raw.get("normalized", normalized))
            except CoordError as exc:
                raise ActionError(str(exc)) from exc
            item.update({"x": x, "y": y, "x2": x2, "y2": y2})
        elif kind == "scroll":
            dx = raw.get("dx", 0)
            dy = raw.get("dy", raw.get("amount", 0))
            if isinstance(dx, bool) or isinstance(dy, bool) or not isinstance(dx, (int, float)) or not isinstance(dy, (int, float)):
                raise ActionError("Scroll amounts must be numbers.")
            dx_i, dy_i = int(dx), int(dy)
            if abs(dx_i) > MAX_SCROLL or abs(dy_i) > MAX_SCROLL:
                raise ActionError("Scroll amount is too large.")
            if dx_i == 0 and dy_i == 0:
                raise ActionError("Scroll needs a direction.")
            item.update({"dx": dx_i, "dy": dy_i})
            point = _optional_point(raw, screen)
            if point:
                item["x"], item["y"] = point
        elif kind == "key_press":
            item["key"] = _clean_key(raw.get("key"))
        elif kind == "hotkey":
            keys = raw.get("keys")
            if not isinstance(keys, list) or not keys:
                raise ActionError("A hotkey needs a list of keys.")
            if len(keys) > MAX_KEYS:
                raise ActionError("Too many keys in that hotkey.")
            cleaned_keys = [_clean_key(key) for key in keys]
            if frozenset(key.lower() for key in cleaned_keys) in BLOCKED_HOTKEYS:
                raise ActionError("That system shortcut is not allowed.")
            item["keys"] = cleaned_keys
        elif kind == "type_text":
            text = raw.get("text")
            if not isinstance(text, str) or text == "":
                raise ActionError("type_text needs some text.")
            if len(text) > MAX_TEXT_LEN:
                raise ActionError("That text is too long.")
            item["text"] = text
        elif kind == "wait":
            seconds = raw.get("seconds", raw.get("duration_sec", 0.2))
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                raise ActionError("Wait time must be a number.")
            wait_for = float(seconds)
            if wait_for < 0 or wait_for > MAX_WAIT_SEC:
                raise ActionError("Wait time must be between 0 and 5 seconds.")
            total_wait += wait_for
            if total_wait > MAX_TOTAL_WAIT_SEC:
                raise ActionError("The total wait time is too long.")
            item["seconds"] = wait_for

        cleaned.append(item)
    return cleaned


class ActionRunner:
    def __init__(
        self,
        state: AppState,
        backend: InputBackend,
        screen_provider: Callable[[], ScreenSize],
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.state = state
        self.backend = backend
        self.screen_provider = screen_provider
        self.sleeper = sleeper or time.sleep
        self.rate_limiter = RateLimiter()

    def _interruptible_wait(self, seconds: float) -> bool:
        end = time.time() + max(0.0, seconds)
        while time.time() < end:
            if self.state.should_cancel():
                return False
            remaining = end - time.time()
            self.sleeper(min(0.05, max(0.0, remaining)))
        return not self.state.should_cancel()

    def _ensure_allowed(self) -> None:
        snap = self.state.snapshot()
        if snap["mode"] == MODE_COACH or snap["emergency_stop"]:
            raise ActionError(
                "Controls are off. Turn on Allow Mouse & Keyboard for a single-player game first.",
                403,
            )

    def run(self, raw_actions: Any, *, skip_rate_limit: bool = False) -> dict[str, Any]:
        self._ensure_allowed()
        if not skip_rate_limit:
            self.rate_limiter.check()

        screen = self.screen_provider()
        actions = validate_actions(raw_actions, screen)

        if self.state.snapshot()["ask_before_acting"]:
            self.state.set_pending_actions(actions)
            return {
                "ok": False,
                "waiting_for_confirmation": True,
                "message": "Please confirm in the helper window before anything is clicked.",
                "action_count": len(actions),
            }

        return self.execute_validated(actions)

    def confirm_pending(self) -> dict[str, Any]:
        self._ensure_allowed()
        pending = self.state.take_pending_actions()
        if not pending:
            raise ActionError("There is nothing waiting for confirmation.", 409)
        return self.execute_validated(pending)

    def cancel_pending(self) -> dict[str, Any]:
        self.state.set_pending_actions(None)
        return {"ok": True, "cancelled": True, "message": "The waiting actions were cancelled."}

    def execute_validated(self, actions: list[dict[str, Any]]) -> dict[str, Any]:
        self._ensure_allowed()
        self.state.mark_action_running(True)
        completed = 0
        try:
            for action in actions:
                if self.state.should_cancel():
                    return {
                        "ok": False,
                        "cancelled": True,
                        "completed_steps": completed,
                        "message": "Stopped. Coach Only mode is on again.",
                    }
                self._run_one(action)
                completed += 1
                if not self._interruptible_wait(STEP_PAUSE_SEC):
                    return {
                        "ok": False,
                        "cancelled": True,
                        "completed_steps": completed,
                        "message": "Stopped. Coach Only mode is on again.",
                    }
            return {
                "ok": True,
                "cancelled": False,
                "completed_steps": completed,
                "message": "Done.",
            }
        finally:
            self.state.mark_action_running(False)

    def _run_one(self, action: dict[str, Any]) -> None:
        kind = action["type"]
        if kind == "move":
            self.backend.move(action["x"], action["y"])
        elif kind == "click":
            if "x" in action:
                self.backend.move(action["x"], action["y"])
            self.backend.click("left", 1)
        elif kind == "double_click":
            if "x" in action:
                self.backend.move(action["x"], action["y"])
            self.backend.click("left", 2)
        elif kind == "right_click":
            if "x" in action:
                self.backend.move(action["x"], action["y"])
            self.backend.click("right", 1)
        elif kind == "drag":
            self.backend.move(action["x"], action["y"])
            self.backend.mouse_down("left")
            steps = 8
            for index in range(1, steps + 1):
                if self.state.should_cancel():
                    self.backend.mouse_up("left")
                    return
                x = int(round(action["x"] + (action["x2"] - action["x"]) * index / steps))
                y = int(round(action["y"] + (action["y2"] - action["y"]) * index / steps))
                self.backend.move(x, y)
            self.backend.mouse_up("left")
        elif kind == "scroll":
            if "x" in action:
                self.backend.move(action["x"], action["y"])
            self.backend.scroll(action["dx"], action["dy"])
        elif kind == "key_press":
            self.backend.key_press(action["key"])
        elif kind == "hotkey":
            self.backend.hotkey(action["keys"])
        elif kind == "type_text":
            self.backend.type_text(action["text"])
        elif kind == "wait":
            self._interruptible_wait(action["seconds"])
