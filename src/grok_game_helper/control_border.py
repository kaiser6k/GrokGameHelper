"""Control Mode screen border state and click-through glow window."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from grok_game_helper.overlay_window import TRANSPARENT, _make_click_through
from grok_game_helper.state import MODE_CONTROL


PILL_TEXT = "Grok in control — Press F12 to Stop"

# Soft outer haze to brighter inner edge.
IDLE_RINGS = (
    ("#0B3A6E", 18),
    ("#1565C0", 12),
    ("#1E88E5", 8),
    ("#4FC3F7", 4),
)
ACTIVE_RINGS = (
    ("#0D47A1", 22),
    ("#1976D2", 14),
    ("#29B6F6", 10),
    ("#80D8FF", 6),
)
PULSE_RINGS = (
    ("#1565C0", 24),
    ("#42A5F5", 16),
    ("#4FC3F7", 12),
    ("#E1F5FE", 6),
)


def border_snapshot(mode: str, action_running: bool, emergency_stop: bool = False) -> dict[str, Any]:
    visible = mode == MODE_CONTROL and not emergency_stop
    pulsing = bool(visible and action_running)
    return {
        "visible": visible,
        "pulsing": pulsing,
        "pill_text": PILL_TEXT if visible else "",
    }


def border_snapshot_from_state(snapshot: dict[str, Any]) -> dict[str, Any]:
    return border_snapshot(
        mode=str(snapshot.get("mode") or ""),
        action_running=bool(snapshot.get("action_running")),
        emergency_stop=bool(snapshot.get("emergency_stop")),
    )


class ControlBorderWindow:
    """Always-on-top click-through blue edge glow, separate from coaching tips."""

    def __init__(self, master: tk.Tk, state_provider) -> None:
        self.master = master
        self.state_provider = state_provider
        self.window = tk.Toplevel(master)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        try:
            self.window.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            self.window.attributes("-alpha", 0.8)
        self.window.configure(bg=TRANSPARENT)
        self.canvas = tk.Canvas(self.window, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self._visible = False
        self._pulse_on = False
        self._place_fullscreen()
        self.window.after(80, self._tick)

    def _place_fullscreen(self) -> None:
        width = self.master.winfo_screenwidth()
        height = self.master.winfo_screenheight()
        self.window.geometry(f"{width}x{height}+0+0")
        self.canvas.config(width=width, height=height)

    def _tick(self) -> None:
        self.refresh()
        try:
            self.window.after(120, self._tick)
        except Exception:
            pass

    def refresh(self) -> None:
        state = border_snapshot_from_state(self.state_provider())
        if not state["visible"]:
            self.hide()
            return
        if state["pulsing"]:
            self._pulse_on = not self._pulse_on
            rings = PULSE_RINGS if self._pulse_on else ACTIVE_RINGS
        else:
            self._pulse_on = False
            rings = IDLE_RINGS
        # Skip the full-screen redraw when the border already looks like this.
        key = (
            rings,
            state["pill_text"],
            bool(state["pulsing"]),
            self.master.winfo_screenwidth(),
            self.master.winfo_screenheight(),
        )
        if self._visible and key == getattr(self, "_last_drawn", None):
            return
        self._last_drawn = key
        self._draw(rings, state["pill_text"], pulsing=state["pulsing"])

    def hide(self) -> None:
        if not self._visible and getattr(self, "_last_drawn", None) is None:
            self._pulse_on = False
            return
        self.canvas.delete("all")
        if self._visible:
            self.window.withdraw()
            self._visible = False
        self._pulse_on = False
        self._last_drawn = None

    def _draw(self, rings: tuple[tuple[str, int], ...], pill_text: str, pulsing: bool) -> None:
        self._place_fullscreen()
        self.canvas.delete("all")
        width = self.master.winfo_screenwidth()
        height = self.master.winfo_screenheight()

        inset = 0
        for color, thickness in rings:
            self.canvas.create_rectangle(
                inset,
                inset,
                width - inset,
                height - inset,
                outline=color,
                width=thickness,
            )
            inset += max(2, thickness // 2)

        self._draw_pill(width, pill_text, pulsing)
        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", True)
        _make_click_through(self.window)
        self._visible = True

    def _draw_pill(self, width: int, text: str, pulsing: bool) -> None:
        pill_w = 360
        pill_h = 34
        x1 = (width - pill_w) // 2
        y1 = 10
        x2 = x1 + pill_w
        y2 = y1 + pill_h
        fill = "#0D47A1" if pulsing else "#123A66"
        outline = "#80D8FF" if pulsing else "#4FC3F7"
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline, width=2)
        self.canvas.create_text(
            (x1 + x2) // 2,
            (y1 + y2) // 2,
            text=text,
            fill="#F4FBFF",
            font=("Segoe UI", 11, "bold"),
        )
