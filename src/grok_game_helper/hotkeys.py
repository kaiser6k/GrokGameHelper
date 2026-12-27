"""Global hotkeys: Ask for Help, clear tips, and emergency Stop."""

from __future__ import annotations

from typing import Callable


class HotkeyService:
    def __init__(
        self,
        on_help: Callable[[], None],
        on_stop: Callable[[], None],
        on_clear: Callable[[], None],
    ) -> None:
        self.on_help = on_help
        self.on_stop = on_stop
        self.on_clear = on_clear
        self._listener = None
        self.available = False
        self.message = "Hotkeys are off."

    def start(self) -> None:
        try:
            from pynput import keyboard
        except Exception:
            self.available = False
            self.message = "Hotkeys need the helper setup to finish."
            return

        try:
            self._listener = keyboard.GlobalHotKeys(
                {
                    "<f12>": self._safe(self.on_stop),
                    "<ctrl>+<shift>+g": self._safe(self.on_help),
                    "<ctrl>+<shift>+x": self._safe(self.on_clear),
                }
            )
            self._listener.start()
            self.available = True
            self.message = "Hotkeys ready: Ctrl+Shift+G ask, F12 stop."
        except Exception:
            self.available = False
            self.message = "Hotkeys could not start. Use the buttons instead."

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    @staticmethod
    def _safe(callback: Callable[[], None]) -> Callable[[], None]:
        def wrapped() -> None:
            try:
                callback()
            except Exception:
                pass

        return wrapped


def start_windows_dictation() -> bool:
    """Ask Windows to open its built-in dictation box. No extra downloads."""
    try:
        from pynput.keyboard import Controller, Key

        keyboard = Controller()
        keyboard.press(Key.cmd)
        keyboard.press("h")
        keyboard.release("h")
        keyboard.release(Key.cmd)
        return True
    except Exception:
        return False
