"""Shared helper state. Every launch starts in Coach Only mode."""

from __future__ import annotations

import threading
from typing import Any


MODE_COACH = "coach"
MODE_CONTROL = "control"

MODE_LABELS = {
    MODE_COACH: "Coach Only — Safe for all games",
    MODE_CONTROL: "Controls ON — Single-player only",
}


class AppState:
    """Thread-safe mode, emergency-stop, and confirmation state."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.mode = MODE_COACH
        self.emergency_stop = False
        self.ask_before_acting = False
        self.action_running = False
        self.pending_actions: list[dict[str, Any]] | None = None
        self.bridge_running = False
        self.bridge_message = "Starting…"
        self.last_help_message = ""
        self.cancel_event = threading.Event()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mode": self.mode,
                "mode_label": MODE_LABELS[self.mode],
                "emergency_stop": self.emergency_stop,
                "ask_before_acting": self.ask_before_acting,
                "action_running": self.action_running,
                "waiting_for_confirmation": self.pending_actions is not None,
                "bridge_running": self.bridge_running,
                "bridge_message": self.bridge_message,
                "last_help_message": self.last_help_message,
            }

    def is_control_allowed(self) -> bool:
        with self._lock:
            return (
                self.mode == MODE_CONTROL
                and not self.emergency_stop
                and not self.cancel_event.is_set()
            )

    def set_ask_before_acting(self, enabled: bool) -> None:
        with self._lock:
            self.ask_before_acting = bool(enabled)

    def enable_control(self) -> None:
        with self._lock:
            self.mode = MODE_CONTROL
            self.emergency_stop = False
            self.cancel_event.clear()

    def disable_control(self) -> None:
        with self._lock:
            self.mode = MODE_COACH
            self.pending_actions = None
            self.action_running = False
            self.cancel_event.set()

    def trigger_emergency_stop(self) -> None:
        with self._lock:
            self.emergency_stop = True
            self.mode = MODE_COACH
            self.action_running = False
            self.pending_actions = None
            self.cancel_event.set()

    def mark_action_running(self, running: bool) -> None:
        with self._lock:
            self.action_running = running

    def set_pending_actions(self, actions: list[dict[str, Any]] | None) -> None:
        with self._lock:
            self.pending_actions = actions

    def take_pending_actions(self) -> list[dict[str, Any]] | None:
        with self._lock:
            pending = self.pending_actions
            self.pending_actions = None
            return pending

    def set_bridge_status(self, running: bool, message: str) -> None:
        with self._lock:
            self.bridge_running = running
            self.bridge_message = message

    def set_help_message(self, message: str) -> None:
        with self._lock:
            self.last_help_message = message

    def should_cancel(self) -> bool:
        return self.cancel_event.is_set() or not self.is_control_allowed()
