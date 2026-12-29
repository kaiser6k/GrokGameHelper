"""Simple floating companion window with large, plain-English controls."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from tkinter import messagebox

from grok_game_helper.control_border import ControlBorderWindow
from grok_game_helper.corner_hud import CornerHud
from grok_game_helper.hotkeys import HotkeyService, start_windows_dictation
from grok_game_helper.icon import ensure_icon, load_tray_image
from grok_game_helper.overlay_window import OverlayWindow
from grok_game_helper.runtime import HelperRuntime
from grok_game_helper.state import MODE_CONTROL, MODE_LABELS
from grok_game_helper.tray import SystemTray, TrayController
from grok_game_helper.webhook import test_webhook


BG = "#FFF8F0"
CARD = "#FFFFFF"
TEXT = "#2C2416"
MUTED = "#6B5E4E"
SAFE_BG = "#E5F6EC"
SAFE_FG = "#1F7A4D"
WARN_BG = "#FFF1D6"
WARN_FG = "#9A5B00"
STOP_BG = "#C62828"
ACCENT = "#2F6FED"
FONT = "Segoe UI"


class CompanionApp:
    def __init__(self, runtime: HelperRuntime) -> None:
        self.runtime = runtime
        self.root = tk.Tk()
        self.root.title("Grok Game Helper")
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.geometry("440x720+40+40")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Unmap>", self._on_unmap)
        self._apply_window_icon()

        self.overlay_window = OverlayWindow(self.root, runtime.overlay)
        self.corner_hud = CornerHud(
            self.root,
            runtime.hud,
            on_send=self.send_hud_question,
            on_toggle_live=self.toggle_live_watch,
            on_open_settings=self.open_settings_from_hud,
        )
        self.control_border = ControlBorderWindow(self.root, self.runtime.state.snapshot)
        self._hidden_to_tray = False
        self._quitting = False
        self.tray_controller = TrayController(self)
        self.tray = None
        self.hotkeys = HotkeyService(
            on_help=lambda: self.root.after(0, self._ask_from_hotkey),
            on_stop=lambda: self.root.after(0, self.stop_now),
            on_clear=lambda: self.root.after(0, self.clear_tips),
        )

        self.status_var = tk.StringVar()
        self.bridge_var = tk.StringVar()
        self.help_var = tk.StringVar(value="Type a question, then tap Ask for Help.")
        self.control_var = tk.BooleanVar(value=False)
        self.ask_var = tk.BooleanVar(value=bool(runtime.settings.get("ask_before_acting")))
        self.confirm_frame: tk.Frame | None = None

        self._build()
        self._refresh()
        self.root.after(400, self._poll)

    def start(self) -> None:
        self.hotkeys.start()
        self._start_tray()
        # Start tucked away in the tray; the corner HUD is the everyday interface.
        if self.tray is not None and self.tray.available:
            self.root.after(0, self.hide_to_tray)
        self.root.mainloop()

    def _apply_window_icon(self) -> None:
        try:
            icon_path = ensure_icon()
            self.root.iconbitmap(default=str(icon_path))
        except Exception:
            try:
                from PIL import ImageTk

                image = load_tray_image()
                self._window_icon = ImageTk.PhotoImage(image)
                self.root.iconphoto(True, self._window_icon)
            except Exception:
                pass

    def _start_tray(self) -> None:
        try:
            image = load_tray_image()
        except Exception:
            return
        tray = SystemTray(self.tray_controller, image)
        if tray.start():
            self.tray = tray

    def _call_ui(self, callback) -> None:
        try:
            self.root.after(0, callback)
        except Exception:
            callback()

    def tray_mode(self) -> str:
        return str(self.runtime.state.snapshot()["mode"])

    def tray_show_window(self) -> None:
        self._call_ui(self.show_window)

    def tray_toggle_window(self) -> None:
        self._call_ui(self.toggle_window)

    def tray_ask_for_help(self) -> None:
        self._call_ui(self._ask_from_tray)

    def tray_clear_tips(self) -> None:
        self._call_ui(self.clear_tips)

    def tray_stop(self) -> None:
        self._call_ui(self.stop_now)

    def tray_quit(self) -> None:
        self._call_ui(self.quit_app)

    def show_window(self) -> None:
        self._hidden_to_tray = False
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.focus_force()

    def hide_to_tray(self) -> None:
        if self.tray is None or not self.tray.available:
            return
        self._hidden_to_tray = True
        self.root.withdraw()
        # Keep the corner HUD visible even if the hidden parent would hide it.
        try:
            self.corner_hud.window.deiconify()
            self.corner_hud.window.attributes("-topmost", True)
        except Exception:
            pass
        if not self.runtime.settings.get("tray_hint_shown"):
            self.tray.notify_first_hide()
            self.runtime.update_settings({"tray_hint_shown": True})

    def toggle_window(self) -> None:
        if self._hidden_to_tray or not self.root.winfo_viewable():
            self.show_window()
        else:
            self.hide_to_tray()

    def _ask_from_tray(self) -> None:
        # Open the corner card instead of the big window.
        self.runtime.hud.expand()

    def _on_unmap(self, event) -> None:
        if self._quitting or event.widget is not self.root:
            return
        if self.root.state() == "iconic":
            self.root.after(0, self.hide_to_tray)

    def _build(self) -> None:
        pad = {"padx": 18, "pady": 6}

        title = tk.Label(
            self.root,
            text="Grok Game Helper",
            bg=BG,
            fg=TEXT,
            font=(FONT, 22, "bold"),
        )
        title.pack(pady=(18, 4))

        subtitle = tk.Label(
            self.root,
            text="A calm helper for your Steam games.",
            bg=BG,
            fg=MUTED,
            font=(FONT, 12),
        )
        subtitle.pack()

        self.status_badge = tk.Label(
            self.root,
            textvariable=self.status_var,
            bg=SAFE_BG,
            fg=SAFE_FG,
            font=(FONT, 13, "bold"),
            padx=12,
            pady=10,
            wraplength=390,
            justify="center",
        )
        self.status_badge.pack(fill="x", padx=18, pady=(14, 6))

        self.bridge_label = tk.Label(
            self.root,
            textvariable=self.bridge_var,
            bg=BG,
            fg=MUTED,
            font=(FONT, 11),
        )
        self.bridge_label.pack()

        ask_btn = tk.Button(
            self.root,
            text="Ask for Help",
            command=self.ask_for_help,
            bg=ACCENT,
            fg="white",
            activebackground="#2458C5",
            activeforeground="white",
            font=(FONT, 16, "bold"),
            relief="flat",
            height=2,
            cursor="hand2",
        )
        ask_btn.pack(fill="x", padx=18, pady=(14, 6))

        tk.Label(
            self.root,
            text="What do you need help with?",
            bg=BG,
            fg=TEXT,
            font=(FONT, 12),
            anchor="w",
        ).pack(fill="x", padx=18)

        self.question = tk.Text(
            self.root,
            height=4,
            font=(FONT, 13),
            wrap="word",
            relief="solid",
            bd=1,
            padx=8,
            pady=8,
        )
        self.question.pack(fill="x", padx=18, pady=(4, 6))

        speak_row = tk.Frame(self.root, bg=BG)
        speak_row.pack(fill="x", padx=18)
        tk.Button(
            speak_row,
            text="Speak instead",
            command=self.speak_question,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 11),
            relief="solid",
            bd=1,
            cursor="hand2",
        ).pack(side="left")
        tk.Label(
            speak_row,
            text="or press Ctrl+Shift+G",
            bg=BG,
            fg=MUTED,
            font=(FONT, 11),
        ).pack(side="left", padx=10)

        self.help_label = tk.Label(
            self.root,
            textvariable=self.help_var,
            bg=BG,
            fg=MUTED,
            font=(FONT, 11),
            wraplength=390,
            justify="left",
        )
        self.help_label.pack(fill="x", padx=18, pady=(6, 8))

        controls = tk.LabelFrame(
            self.root,
            text="Mouse and keyboard",
            bg=BG,
            fg=TEXT,
            font=(FONT, 12, "bold"),
            padx=10,
            pady=8,
        )
        controls.pack(fill="x", padx=18, pady=6)

        self.control_check = tk.Checkbutton(
            controls,
            text="Allow Mouse & Keyboard",
            variable=self.control_var,
            command=self._toggle_control,
            bg=BG,
            fg=TEXT,
            font=(FONT, 13, "bold"),
            activebackground=BG,
            selectcolor=CARD,
            anchor="w",
        )
        self.control_check.pack(fill="x")

        tk.Label(
            controls,
            text="Off when the helper starts. For single-player games only.",
            bg=BG,
            fg=MUTED,
            font=(FONT, 10),
            wraplength=370,
            justify="left",
            anchor="w",
        ).pack(fill="x")

        tk.Checkbutton(
            controls,
            text="Ask before acting",
            variable=self.ask_var,
            command=self._toggle_ask,
            bg=BG,
            fg=TEXT,
            font=(FONT, 12),
            activebackground=BG,
            selectcolor=CARD,
            anchor="w",
        ).pack(fill="x", pady=(6, 0))

        self.confirm_holder = tk.Frame(self.root, bg=BG)
        self.confirm_holder.pack(fill="x", padx=18)

        stop_btn = tk.Button(
            self.root,
            text="STOP  (F12)",
            command=self.stop_now,
            bg=STOP_BG,
            fg="white",
            activebackground="#8E1B1B",
            activeforeground="white",
            font=(FONT, 18, "bold"),
            relief="flat",
            height=2,
            cursor="hand2",
        )
        stop_btn.pack(fill="x", padx=18, pady=(12, 8))

        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(fill="x", padx=18, pady=(0, 16))
        tk.Button(
            bottom,
            text="Clear tips",
            command=self.clear_tips,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 12),
            relief="solid",
            bd=1,
            cursor="hand2",
            width=12,
        ).pack(side="left")
        tk.Button(
            bottom,
            text="Settings",
            command=self.open_settings,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 12),
            relief="solid",
            bd=1,
            cursor="hand2",
            width=12,
        ).pack(side="right")

    def _refresh(self) -> None:
        snap = self.runtime.state.snapshot()
        self.status_var.set(MODE_LABELS[snap["mode"]])
        if snap["mode"] == MODE_CONTROL:
            self.status_badge.configure(bg=WARN_BG, fg=WARN_FG)
        else:
            self.status_badge.configure(bg=SAFE_BG, fg=SAFE_FG)
        bridge = "Helper link: Ready" if snap["bridge_running"] else f"Helper link: {snap['bridge_message']}"
        self.bridge_var.set(bridge)
        self.control_var.set(snap["mode"] == MODE_CONTROL)
        if snap["last_help_message"]:
            self.help_var.set(snap["last_help_message"])
        self._sync_confirm_bar(snap["waiting_for_confirmation"])
        if self.tray is not None:
            self.tray.update_tooltip()
        self.control_border.refresh()
        self._refresh_game_badge()

    def _refresh_game_badge(self) -> None:
        try:
            game = self.runtime.detected_game()
        except Exception:
            game = None
        self.runtime.hud.set_game(str(game.get("label")) if game else "")

    def _poll(self) -> None:
        self._refresh()
        self.root.after(400, self._poll)

    def _sync_confirm_bar(self, waiting: bool) -> None:
        if waiting and self.confirm_frame is None:
            frame = tk.Frame(self.confirm_holder, bg="#FFF1D6", padx=8, pady=8)
            tk.Label(
                frame,
                text="Grok Bot wants to click or type. Is that OK?",
                bg="#FFF1D6",
                fg=TEXT,
                font=(FONT, 11, "bold"),
                wraplength=370,
            ).pack()
            row = tk.Frame(frame, bg="#FFF1D6")
            row.pack(pady=(6, 0))
            tk.Button(row, text="Yes, do it", command=self._confirm_actions, bg=ACCENT, fg="white", font=(FONT, 11, "bold"), relief="flat").pack(side="left", padx=4)
            tk.Button(row, text="No", command=self._cancel_actions, bg=CARD, fg=TEXT, font=(FONT, 11), relief="solid", bd=1).pack(side="left", padx=4)
            frame.pack(fill="x", pady=6)
            self.confirm_frame = frame
        elif not waiting and self.confirm_frame is not None:
            self.confirm_frame.destroy()
            self.confirm_frame = None

    def _question_text(self) -> str:
        return self.question.get("1.0", "end").strip()

    def ask_for_help(self, snapshot: dict | None = None) -> None:
        question = self._question_text()
        self.help_var.set("Taking a picture of the screen…")

        def work() -> None:
            result = self.runtime.ask_for_help(question, snapshot=snapshot)
            self.root.after(0, lambda: self.help_var.set(result["message"]))

        threading.Thread(target=work, daemon=True).start()

    def _ask_from_hotkey(self) -> None:
        """Ctrl+Shift+G opens the corner card. The big window stays hidden."""
        self.runtime.hud.expand()

    def send_hud_question(self, question: str) -> None:
        """Send a question typed in the corner HUD, using a fresh screenshot."""
        # Leave HUD "thinking" to the runtime, which sets it only after the
        # single-flight lock is acquired. A busy reply must not overwrite the
        # in-flight question.
        self.help_var.set("Thinking…")

        def work() -> None:
            try:
                snapshot = self.runtime.capture_help_snapshot()
            except Exception as exc:
                message = str(exc) or "Could not take a picture of the screen."
                self.runtime.hud.failed(message)
                self.root.after(0, lambda: self.help_var.set(message))
                return
            result = self.runtime.ask_for_help(question, snapshot=snapshot)
            text = result.get("reply") or result.get("message") or "Sent."
            self.root.after(0, lambda: self.help_var.set(text))

        threading.Thread(target=work, daemon=True).start()

    def toggle_live_watch(self) -> None:
        def work() -> None:
            self.runtime.toggle_live()

        threading.Thread(target=work, daemon=True).start()

    def open_settings_from_hud(self) -> None:
        self.show_window()
        self.open_settings()

    def speak_question(self) -> None:
        self.question.focus_set()
        if sys.platform == "win32" and start_windows_dictation():
            self.help_var.set("Speak now. Windows will type what you say.")
        else:
            self.help_var.set("Press the Windows key and H, then speak.")

    def _toggle_control(self) -> None:
        want_on = bool(self.control_var.get())
        if want_on:
            allowed = messagebox.askokcancel(
                "Single-player only",
                "This lets Grok move your mouse and press keys.\n\n"
                "Only use this in single-player games.\n"
                "Do not use this in online or multiplayer games.\n"
                "Some games may treat extra control as cheating.\n\n"
                "Press F12 or the red STOP button to turn this off right away.",
                parent=self.root,
            )
            if not allowed:
                self.control_var.set(False)
                return
            self.runtime.enable_control()
        else:
            self.runtime.disable_control()
            self.control_border.hide()
        self._refresh()

    def _toggle_ask(self) -> None:
        self.runtime.set_ask_before_acting(bool(self.ask_var.get()))

    def stop_now(self) -> None:
        self.runtime.emergency_stop()
        self.control_var.set(False)
        self.help_var.set("Stopped. Coach Only mode is on.")
        self.control_border.hide()
        self._refresh()

    def clear_tips(self) -> None:
        self.runtime.clear_overlay()

    def _confirm_actions(self) -> None:
        def work() -> None:
            try:
                result = self.runtime.confirm_actions()
                message = result.get("message", "Done.")
            except Exception as exc:
                message = str(exc)
            self.root.after(0, lambda: self.help_var.set(message))

        threading.Thread(target=work, daemon=True).start()

    def _cancel_actions(self) -> None:
        self.runtime.cancel_pending_actions()
        self.help_var.set("Okay, nothing was clicked.")

    def open_settings(self) -> None:
        SettingsDialog(self.root, self.runtime)

    def _on_close(self) -> None:
        if self.tray is not None and self.tray.available:
            self.hide_to_tray()
            return
        self.quit_app()

    def quit_app(self) -> None:
        self._quitting = True
        self.runtime.emergency_stop()
        self.runtime.shutdown()
        self.hotkeys.stop()
        try:
            from grok_game_helper.webhook import close_http_client

            close_http_client()
        except Exception:
            pass
        if self.tray is not None:
            self.tray.stop()
        self.root.destroy()


class SettingsDialog:
    def __init__(self, parent: tk.Tk, runtime: HelperRuntime) -> None:
        self.runtime = runtime
        self.win = tk.Toplevel(parent)
        self.win.title("Settings")
        self.win.configure(bg=BG)
        self.win.attributes("-topmost", True)
        self.win.resizable(False, False)
        self.win.transient(parent)
        self.win.grab_set()

        settings = runtime.settings
        self.url_var = tk.StringVar(value=settings.get("webhook_url", ""))
        self.secret_var = tk.StringVar(value=settings.get("webhook_secret", ""))
        self.port_var = tk.StringVar(value=str(settings.get("bridge_port", 8770)))
        self.host_var = tk.StringVar(value=settings.get("bind_host", "127.0.0.1"))
        self.token_var = tk.StringVar(value=settings.get("bridge_token", ""))
        self.timeout_var = tk.StringVar(value=str(settings.get("overlay_timeout_sec", 15)))
        self.result_var = tk.StringVar(value="")

        self._row("Grok Bot webhook address", self.url_var)
        self._row("Webhook secret (optional)", self.secret_var, secret=True)
        self._row("Helper port", self.port_var)
        self._row("This PC address", self.host_var)
        self._row("Helper password", self.token_var, secret=True)
        self._row("How long tips stay (seconds)", self.timeout_var)

        tk.Label(
            self.win,
            text="Use 127.0.0.1 unless Grok Bot connects over Tailscale.\n"
            "If you change the port or address, close and open the helper again.",
            bg=BG,
            fg=MUTED,
            font=(FONT, 10),
            justify="left",
            wraplength=380,
        ).pack(fill="x", padx=16, pady=(4, 8))

        btns = tk.Frame(self.win, bg=BG)
        btns.pack(fill="x", padx=16, pady=8)
        tk.Button(btns, text="Test Connection", command=self._test, bg=CARD, fg=TEXT, font=(FONT, 11), relief="solid", bd=1).pack(side="left")
        tk.Button(btns, text="Save", command=self._save, bg=ACCENT, fg="white", font=(FONT, 11, "bold"), relief="flat").pack(side="right")

        tk.Label(self.win, textvariable=self.result_var, bg=BG, fg=TEXT, font=(FONT, 11), wraplength=380, justify="left").pack(fill="x", padx=16, pady=(0, 14))

    def _row(self, label: str, variable: tk.StringVar, secret: bool = False) -> None:
        tk.Label(self.win, text=label, bg=BG, fg=TEXT, font=(FONT, 11), anchor="w").pack(fill="x", padx=16, pady=(10, 2))
        entry = tk.Entry(self.win, textvariable=variable, font=(FONT, 12), show="*" if secret else "")
        entry.pack(fill="x", padx=16)

    def _save(self) -> None:
        try:
            self.runtime.update_settings(
                {
                    "webhook_url": self.url_var.get().strip(),
                    "webhook_secret": self.secret_var.get(),
                    "bridge_port": self.port_var.get().strip(),
                    "bind_host": self.host_var.get().strip() or "127.0.0.1",
                    "bridge_token": self.token_var.get().strip(),
                    "overlay_timeout_sec": self.timeout_var.get().strip(),
                }
            )
        except ValueError as exc:
            self.result_var.set(str(exc))
            return
        self.result_var.set("Saved.")

    def _test(self) -> None:
        # Run the network checks on a background thread so the window, and the
        # F12 Stop hotkey that is delivered through it, never freeze.
        self._save()
        host = self.runtime.settings["bind_host"]
        port = self.runtime.settings["bridge_port"]
        token = self.runtime.settings["bridge_token"]
        webhook_url = str(self.runtime.settings.get("webhook_url") or "")
        webhook_secret = str(self.runtime.settings.get("webhook_secret") or "")
        self.result_var.set("Testing…")

        def work() -> None:
            messages: list[str] = []
            try:
                import httpx

                response = httpx.get(
                    f"http://{host}:{port}/status",
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=4.0,
                )
                if response.status_code == 200:
                    messages.append("Helper link is working.")
                else:
                    messages.append("Helper link answered, but the password may be wrong.")
            except Exception:
                messages.append("Could not reach the helper link. Close and open the helper after changing the port.")

            webhook_result = test_webhook(webhook_url, webhook_secret)
            messages.append(webhook_result["message"])
            text = " ".join(messages)
            try:
                self.win.after(0, lambda: self.result_var.set(text))
            except Exception:
                pass

        threading.Thread(target=work, name="grok-helper-test-connection", daemon=True).start()
