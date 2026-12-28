"""Transparent, click-through, always-on-top coaching overlay for Windows."""

from __future__ import annotations

import json
import sys
import time
import tkinter as tk
from typing import Any

from grok_game_helper.overlay import OverlayManager


TRANSPARENT = "#FF00FF"


def _make_click_through(window: tk.Misc) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        gwl_exstyle = -20
        ws_ex_layered = 0x00080000
        ws_ex_transparent = 0x00000020
        ws_ex_topmost = 0x00000008
        ws_ex_noactivate = 0x08000000
        ws_ex_toolwindow = 0x00000080
        style = ctypes.windll.user32.GetWindowLongW(hwnd, gwl_exstyle)
        style |= ws_ex_layered | ws_ex_transparent | ws_ex_topmost | ws_ex_noactivate | ws_ex_toolwindow
        ctypes.windll.user32.SetWindowLongW(hwnd, gwl_exstyle, style)
        hwnd_topmost = -1
        swp_nomove = 0x0002
        swp_nosize = 0x0001
        swp_noactivate = 0x0010
        swp_showwindow = 0x0040
        ctypes.windll.user32.SetWindowPos(
            hwnd,
            hwnd_topmost,
            0,
            0,
            0,
            0,
            swp_nomove | swp_nosize | swp_noactivate | swp_showwindow,
        )
    except Exception:
        pass


class OverlayWindow:
    def __init__(self, master: tk.Tk, manager: OverlayManager) -> None:
        self.master = master
        self.manager = manager
        self.window = tk.Toplevel(master)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        try:
            self.window.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            self.window.attributes("-alpha", 0.85)
        self.window.configure(bg=TRANSPARENT)
        self.canvas = tk.Canvas(
            self.window,
            bg=TRANSPARENT,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self._visible = False
        self._dirty = True
        self._last_drawn: tuple[Any, ...] | None = None
        manager.add_listener(self._schedule_redraw)
        self._place_fullscreen()
        self.window.after(200, self._tick)

    def _place_fullscreen(self) -> None:
        width = self.master.winfo_screenwidth()
        height = self.master.winfo_screenheight()
        self.window.geometry(f"{width}x{height}+0+0")
        self.canvas.config(width=width, height=height)

    def _schedule_redraw(self) -> None:
        self._dirty = True
        try:
            self.master.after(0, self.redraw)
        except Exception:
            pass

    def _tick(self) -> None:
        # Only redraw when something changed (a new tip, a clear, or an expiry).
        # Idle checks are cheap, so gaming has almost no overlay redraw cost.
        try:
            expires_at = getattr(self.manager, "expires_at", None)
            expired = bool(self._visible and expires_at is not None and time.time() >= expires_at)
            if self._dirty or expired:
                self.redraw()
        except Exception:
            pass
        try:
            self.window.after(250, self._tick)
        except Exception:
            pass

    def redraw(self) -> None:
        snapshot = self.manager.snapshot()
        self._dirty = False
        if not snapshot["active"]:
            if self._visible:
                self.canvas.delete("all")
                self.window.withdraw()
                self._visible = False
            self._last_drawn = None
            return

        key = (
            snapshot["tip"],
            json.dumps(snapshot["highlights"], sort_keys=True, default=str),
            self.master.winfo_screenwidth(),
            self.master.winfo_screenheight(),
        )
        if self._visible and key == self._last_drawn:
            return
        self._last_drawn = key
        self.canvas.delete("all")

        self._place_fullscreen()
        if snapshot["tip"]:
            self._draw_banner(snapshot["tip"])
        for item in snapshot["highlights"]:
            self._draw_highlight(item)

        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", True)
        _make_click_through(self.window)
        self._visible = True

    def _draw_banner(self, tip: str) -> None:
        width = self.master.winfo_screenwidth()
        pad_x = 28
        banner_w = min(width - 80, 920)
        x1 = (width - banner_w) // 2
        y1 = 64
        x2 = x1 + banner_w
        y2 = y1 + 78
        self.canvas.create_rectangle(x1, y1, x2, y2, fill="#FFF4D6", outline="#C48A12", width=3)
        self.canvas.create_text(
            (x1 + x2) // 2,
            (y1 + y2) // 2,
            text=tip,
            fill="#2C2416",
            font=("Segoe UI", 18, "bold"),
            width=banner_w - pad_x * 2,
            justify="center",
        )

    def _draw_highlight(self, item: dict[str, Any]) -> None:
        color = item.get("color") or "#FFD54A"
        kind = item["type"]
        if kind == "circle":
            r = item["radius"]
            self.canvas.create_oval(
                item["x"] - r,
                item["y"] - r,
                item["x"] + r,
                item["y"] + r,
                outline=color,
                width=5,
            )
            self._draw_caption(item, item["x"], item["y"] - r - 16)
        elif kind == "box":
            self.canvas.create_rectangle(
                item["x"],
                item["y"],
                item["x"] + item["width"],
                item["y"] + item["height"],
                outline=color,
                width=5,
            )
            self._draw_caption(item, item["x"], max(16, item["y"] - 16))
        elif kind == "arrow":
            self.canvas.create_line(
                item["x"],
                item["y"],
                item["x2"],
                item["y2"],
                fill=color,
                width=6,
                arrow=tk.LAST,
                arrowshape=(18, 22, 8),
            )
            self._draw_caption(item, item["x2"], item["y2"] - 18)
        elif kind == "label":
            self._draw_caption(item, item["x"], item["y"], force=True)

    def _draw_caption(self, item: dict[str, Any], x: int, y: int, force: bool = False) -> None:
        number = item.get("number")
        text = item.get("text") or ""
        if not force and number is None and not text:
            return
        label = text
        if number is not None:
            badge = str(number)
            self.canvas.create_oval(x - 16, y - 16, x + 16, y + 16, fill="#1E88E5", outline="#FFFFFF", width=2)
            self.canvas.create_text(x, y, text=badge, fill="#FFFFFF", font=("Segoe UI", 14, "bold"))
            if label:
                self.canvas.create_text(
                    x + 24,
                    y,
                    text=label,
                    fill="#FFFFFF",
                    font=("Segoe UI", 14, "bold"),
                    anchor="w",
                )
        elif label:
            self.canvas.create_text(
                x,
                y,
                text=label,
                fill="#FFFFFF",
                font=("Segoe UI", 14, "bold"),
                anchor="w",
            )
