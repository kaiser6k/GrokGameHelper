"""Compact corner-docked HUD: a small pill that expands into a corner card.

The HUD is interactive (not click-through) so you can type a question in it.
It stays in a screen corner and does not raise the big helper window.
"""

from __future__ import annotations

import sys
import tkinter as tk
from typing import Any, Callable

from grok_game_helper.hud import HudModel

HUD_BG = "#151A24"
HUD_PANEL = "#1E2533"
HUD_TEXT = "#F4F6FA"
HUD_MUTED = "#9AA6B8"
HUD_ACCENT = "#2F6FED"
HUD_BORDER = "#33405A"
FONT = "Segoe UI"
CARD_WIDTH = 340
PILL_WIDTH = 236
PILL_HEIGHT = 36
MARGIN = 14

STATUS_COLORS = {
    "idle": "#8A94A6",
    "live": "#2ECC71",
    "thinking": "#F5B041",
    "reply": "#4DA3FF",
}
STATUS_LABELS = {
    "idle": "Idle",
    "live": "Live",
    "thinking": "Thinking…",
    "reply": "Reply",
}


def corner_position(corner: str, screen_w: int, screen_h: int, width: int, height: int, margin: int = MARGIN) -> tuple[int, int]:
    right = max(0, screen_w - width - margin)
    bottom = max(0, screen_h - height - margin)
    if corner == "top-left":
        return margin, margin
    if corner == "bottom-right":
        return right, bottom
    if corner == "bottom-left":
        return margin, bottom
    return right, margin


class CornerHud:
    def __init__(
        self,
        master: tk.Tk,
        model: HudModel,
        *,
        on_send: Callable[[str], None],
        on_toggle_live: Callable[[], None],
        on_open_settings: Callable[[], None],
    ) -> None:
        self.master = master
        self.model = model
        self.on_send = on_send
        self.on_toggle_live = on_toggle_live
        self.on_open_settings = on_open_settings
        self.window = tk.Toplevel(master)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        try:
            self.window.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        self.window.configure(bg=HUD_BORDER)
        self.body = tk.Frame(self.window, bg=HUD_BG)
        self.body.pack(fill="both", expand=True, padx=1, pady=1)
        self._built_view: str | None = None
        self._last_revision = -1
        self._drag_origin: tuple[int, int] | None = None
        self.question_entry: tk.Entry | None = None
        self.answer_label: tk.Label | None = None
        model.add_listener(self._schedule_refresh)
        self.refresh(force=True)
        self.window.deiconify()

    # ------------------------------------------------------------ drawing

    def _schedule_refresh(self) -> None:
        try:
            self.master.after(0, self.refresh)
        except Exception:
            pass

    def refresh(self, force: bool = False) -> None:
        snap = self.model.snapshot()
        if not force and snap["revision"] == self._last_revision:
            return
        self._last_revision = snap["revision"]
        if snap["view"] != self._built_view:
            self._build(snap["view"])
            self._built_view = snap["view"]
        self._update(snap)
        self._place(snap)

    def _clear(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()
        self.question_entry = None
        self.answer_label = None

    def _dot(self, parent: tk.Misc, status: str) -> tk.Canvas:
        dot = tk.Canvas(parent, width=12, height=12, bg=parent["bg"], highlightthickness=0, bd=0)
        dot.create_oval(2, 2, 11, 11, fill=STATUS_COLORS.get(status, "#8A94A6"), outline="")
        return dot

    def _build(self, view: str) -> None:
        self._clear()
        if view == "expanded":
            self._build_card()
        else:
            self._build_pill()

    def _build_pill(self) -> None:
        row = tk.Frame(self.body, bg=HUD_BG, padx=10, pady=6, cursor="hand2")
        row.pack(fill="both", expand=True)
        self.pill_dot = self._dot(row, "idle")
        self.pill_dot.pack(side="left")
        self.pill_status = tk.Label(row, text="Idle", bg=HUD_BG, fg=HUD_TEXT, font=(FONT, 10, "bold"))
        self.pill_status.pack(side="left", padx=(6, 6))
        self.pill_game = tk.Label(row, text="", bg=HUD_ACCENT, fg="white", font=(FONT, 9, "bold"), padx=5)
        self.pill_hint = tk.Label(row, text="Ctrl+Shift+G", bg=HUD_BG, fg=HUD_MUTED, font=(FONT, 9))
        self.pill_hint.pack(side="right")
        for widget in (row, self.pill_dot, self.pill_status, self.pill_game, self.pill_hint):
            widget.bind("<Button-1>", lambda _e: self.model.expand())

    def _small_button(self, parent: tk.Misc, text: str, command: Callable[[], None], accent: bool = False) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=HUD_ACCENT if accent else HUD_PANEL,
            fg="white" if accent else HUD_TEXT,
            activebackground=HUD_ACCENT,
            activeforeground="white",
            font=(FONT, 9, "bold" if accent else "normal"),
            relief="flat",
            bd=0,
            padx=8,
            pady=3,
            cursor="hand2",
        )

    def _build_card(self) -> None:
        card = tk.Frame(self.body, bg=HUD_BG, padx=12, pady=10)
        card.pack(fill="both", expand=True)

        header = tk.Frame(card, bg=HUD_BG)
        header.pack(fill="x")
        self.card_dot = self._dot(header, "idle")
        self.card_dot.pack(side="left")
        self.card_status = tk.Label(header, text="Idle", bg=HUD_BG, fg=HUD_TEXT, font=(FONT, 10, "bold"))
        self.card_status.pack(side="left", padx=(6, 6))
        self.card_game = tk.Label(header, text="", bg=HUD_ACCENT, fg="white", font=(FONT, 9, "bold"), padx=5)
        tk.Button(
            header,
            text="✕",
            command=self.model.collapse,
            bg=HUD_BG,
            fg=HUD_MUTED,
            activebackground=HUD_PANEL,
            relief="flat",
            bd=0,
            font=(FONT, 10, "bold"),
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            header,
            text="⚙",
            command=self.on_open_settings,
            bg=HUD_BG,
            fg=HUD_MUTED,
            activebackground=HUD_PANEL,
            relief="flat",
            bd=0,
            font=(FONT, 11),
            cursor="hand2",
        ).pack(side="right", padx=(0, 4))

        self.question_entry = tk.Entry(
            card,
            bg=HUD_PANEL,
            fg=HUD_TEXT,
            insertbackground=HUD_TEXT,
            relief="flat",
            font=(FONT, 11),
        )
        self.question_entry.pack(fill="x", pady=(10, 6), ipady=5)
        self.question_entry.bind("<Return>", self._send)
        self.question_entry.bind("<Escape>", lambda _e: self.model.collapse())
        self.window.bind("<Escape>", lambda _e: self.model.collapse())

        buttons = tk.Frame(card, bg=HUD_BG)
        buttons.pack(fill="x")
        self._small_button(buttons, "Send", lambda: self._send(None), accent=True).pack(side="left")
        self.live_button = self._small_button(buttons, "Live Watch: Off", self.on_toggle_live)
        self.live_button.pack(side="left", padx=(6, 0))
        self._small_button(buttons, "Collapse", self.model.collapse).pack(side="right")

        self.answer_label = tk.Label(
            card,
            text="",
            bg=HUD_PANEL,
            fg=HUD_TEXT,
            font=(FONT, 10),
            wraplength=CARD_WIDTH - 44,
            justify="left",
            anchor="nw",
            padx=8,
            pady=8,
        )
        self.answer_label.pack(fill="x", pady=(8, 0))
        try:
            self.question_entry.focus_set()
        except Exception:
            pass

    def _update(self, snap: dict[str, Any]) -> None:
        status = snap["status"]
        color = STATUS_COLORS.get(status, "#8A94A6")
        label = STATUS_LABELS.get(status, status)
        game = snap.get("game_label") or ""
        if snap["view"] == "expanded":
            self.card_dot.delete("all")
            self.card_dot.create_oval(2, 2, 11, 11, fill=color, outline="")
            self.card_status.configure(text=label)
            if game:
                self.card_game.configure(text=game)
                self.card_game.pack(side="left")
            else:
                self.card_game.pack_forget()
            self.live_button.configure(text="Live Watch: On" if snap["live_enabled"] else "Live Watch: Off")
            if self.answer_label is not None:
                if status == "thinking":
                    self.answer_label.configure(text="Thinking…", fg=STATUS_COLORS["thinking"])
                elif snap["answer"]:
                    self.answer_label.configure(text=snap["answer"], fg=HUD_TEXT)
                else:
                    self.answer_label.configure(
                        text="Type a question and press Enter. Esc collapses.", fg=HUD_MUTED
                    )
        else:
            self.pill_dot.delete("all")
            self.pill_dot.create_oval(2, 2, 11, 11, fill=color, outline="")
            self.pill_status.configure(text=label)
            if game:
                self.pill_game.configure(text=game)
                self.pill_game.pack(side="left")
            else:
                self.pill_game.pack_forget()

    def _place(self, snap: dict[str, Any]) -> None:
        self.window.update_idletasks()
        if snap["view"] == "expanded":
            width = CARD_WIDTH
            height = max(150, self.body.winfo_reqheight() + 2)
        else:
            width = PILL_WIDTH
            height = PILL_HEIGHT
        x, y = corner_position(
            snap.get("corner") or "top-right",
            self.master.winfo_screenwidth(),
            self.master.winfo_screenheight(),
            width,
            height,
        )
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.attributes("-topmost", True)

    def _send(self, _event: Any) -> str:
        if self.question_entry is None:
            return "break"
        question = self.question_entry.get().strip()
        self.question_entry.delete(0, "end")
        self.on_send(question)
        return "break"

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass
