"""Corner HUD state, independent of the Tk window so it can be tested anywhere.

Views:
- "pill": small badge in the corner (default).
- "expanded": compact corner card with the question box and latest answer.

Status (shown by the colored dot):
- "idle": nothing happening.
- "live": Live Watch is on.
- "thinking": a help request was sent and no reply has arrived yet.
- "reply": a reply or tip is showing.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

VIEWS = ("pill", "expanded")
STATUSES = ("idle", "live", "thinking", "reply")
CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")
MAX_ANSWER_LEN = 1200


class HudModel:
    def __init__(self, corner: str = "top-right", clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.RLock()
        self.corner = corner if corner in CORNERS else "top-right"
        self.clock = clock
        self.view = "pill"
        self.status = "idle"
        self.live_enabled = False
        self.game_label = ""
        self.answer = ""
        self.answer_source = ""
        self.question = ""
        self.revision = 0
        self._listeners: list[Callable[[], None]] = []

    # ------------------------------------------------------------ listeners

    def add_listener(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._listeners.append(callback)

    def _changed_unlocked(self) -> None:
        self.revision += 1

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:
                pass

    # ------------------------------------------------------------ actions

    def expand(self) -> dict[str, Any]:
        with self._lock:
            self.view = "expanded"
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def collapse(self) -> dict[str, Any]:
        with self._lock:
            self.view = "pill"
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def toggle(self) -> dict[str, Any]:
        with self._lock:
            expanded = self.view == "expanded"
        return self.collapse() if expanded else self.expand()

    def hotkey(self) -> dict[str, Any]:
        """Ctrl+Shift+G opens the corner card. It never raises the big window."""
        return self.expand()

    def set_question(self, question: str) -> None:
        with self._lock:
            self.question = question or ""

    def thinking(self, question: str = "") -> dict[str, Any]:
        with self._lock:
            self.status = "thinking"
            self.question = question or self.question
            self.view = "expanded"
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def reply(self, text: str, source: str = "overlay") -> dict[str, Any]:
        text = (text or "").strip()
        if len(text) > MAX_ANSWER_LEN:
            text = text[: MAX_ANSWER_LEN - 1] + "…"
        with self._lock:
            self.answer = text
            self.answer_source = source
            self.status = "reply" if text else self._resting_status_unlocked()
            if text:
                self.view = "expanded"
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def failed(self, message: str) -> dict[str, Any]:
        return self.reply(message, source="error")

    def set_live(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.live_enabled = bool(enabled)
            if self.status in {"idle", "live"}:
                self.status = self._resting_status_unlocked()
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def set_game(self, label: str) -> None:
        label = label or ""
        with self._lock:
            if label == self.game_label:
                return
            self.game_label = label
            self._changed_unlocked()
        self._notify()

    def clear_answer(self) -> dict[str, Any]:
        with self._lock:
            self.answer = ""
            self.answer_source = ""
            self.status = self._resting_status_unlocked()
            self._changed_unlocked()
        self._notify()
        return self.snapshot()

    def set_corner(self, corner: str) -> None:
        if corner not in CORNERS:
            return
        with self._lock:
            self.corner = corner
            self._changed_unlocked()
        self._notify()

    def _resting_status_unlocked(self) -> str:
        return "live" if self.live_enabled else "idle"

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "view": self.view,
                "status": self.status,
                "live_enabled": self.live_enabled,
                "game_label": self.game_label,
                "answer": self.answer,
                "answer_source": self.answer_source,
                "question": self.question,
                "corner": self.corner,
                "revision": self.revision,
            }
