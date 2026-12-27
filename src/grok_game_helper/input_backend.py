"""Mouse and keyboard backends. Tests use the recording backend."""

from __future__ import annotations

from typing import Any, Protocol


class InputBackend(Protocol):
    def move(self, x: int, y: int) -> None: ...
    def click(self, button: str = "left", count: int = 1) -> None: ...
    def mouse_down(self, button: str = "left") -> None: ...
    def mouse_up(self, button: str = "left") -> None: ...
    def scroll(self, dx: int, dy: int) -> None: ...
    def key_press(self, key: str) -> None: ...
    def hotkey(self, keys: list[str]) -> None: ...
    def type_text(self, text: str) -> None: ...


class RecordingInputBackend:
    """Records actions without touching the real mouse or keyboard."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.position = (0, 0)

    def move(self, x: int, y: int) -> None:
        self.position = (x, y)
        self.events.append({"type": "move", "x": x, "y": y})

    def click(self, button: str = "left", count: int = 1) -> None:
        self.events.append({"type": "click", "button": button, "count": count, "x": self.position[0], "y": self.position[1]})

    def mouse_down(self, button: str = "left") -> None:
        self.events.append({"type": "mouse_down", "button": button})

    def mouse_up(self, button: str = "left") -> None:
        self.events.append({"type": "mouse_up", "button": button})

    def scroll(self, dx: int, dy: int) -> None:
        self.events.append({"type": "scroll", "dx": dx, "dy": dy})

    def key_press(self, key: str) -> None:
        self.events.append({"type": "key_press", "key": key})

    def hotkey(self, keys: list[str]) -> None:
        self.events.append({"type": "hotkey", "keys": list(keys)})

    def type_text(self, text: str) -> None:
        self.events.append({"type": "type_text", "text": text})


class PynputInputBackend:
    """Real Windows mouse and keyboard control."""

    def __init__(self) -> None:
        from pynput.keyboard import Controller as KeyboardController
        from pynput.mouse import Button, Controller as MouseController

        self._mouse = MouseController()
        self._keyboard = KeyboardController()
        self._buttons = {
            "left": Button.left,
            "right": Button.right,
            "middle": Button.middle,
        }

    def move(self, x: int, y: int) -> None:
        self._mouse.position = (x, y)

    def click(self, button: str = "left", count: int = 1) -> None:
        self._mouse.click(self._buttons.get(button, self._buttons["left"]), count)

    def mouse_down(self, button: str = "left") -> None:
        self._mouse.press(self._buttons.get(button, self._buttons["left"]))

    def mouse_up(self, button: str = "left") -> None:
        self._mouse.release(self._buttons.get(button, self._buttons["left"]))

    def scroll(self, dx: int, dy: int) -> None:
        self._mouse.scroll(dx, dy)

    def _resolve_key(self, name: str):
        from pynput.keyboard import Key, KeyCode

        lowered = name.strip().lower()
        special = {
            "ctrl": Key.ctrl,
            "control": Key.ctrl,
            "alt": Key.alt,
            "shift": Key.shift,
            "win": Key.cmd,
            "cmd": Key.cmd,
            "enter": Key.enter,
            "return": Key.enter,
            "esc": Key.esc,
            "escape": Key.esc,
            "tab": Key.tab,
            "space": Key.space,
            "backspace": Key.backspace,
            "delete": Key.delete,
            "up": Key.up,
            "down": Key.down,
            "left": Key.left,
            "right": Key.right,
            "home": Key.home,
            "end": Key.end,
            "pageup": Key.page_up,
            "pagedown": Key.page_down,
            "f1": Key.f1,
            "f2": Key.f2,
            "f3": Key.f3,
            "f4": Key.f4,
            "f5": Key.f5,
            "f6": Key.f6,
            "f7": Key.f7,
            "f8": Key.f8,
            "f9": Key.f9,
            "f10": Key.f10,
            "f11": Key.f11,
            "f12": Key.f12,
        }
        if lowered in special:
            return special[lowered]
        if len(name) == 1:
            return KeyCode.from_char(name)
        raise ValueError(f"Unknown key: {name}")

    def key_press(self, key: str) -> None:
        resolved = self._resolve_key(key)
        self._keyboard.press(resolved)
        self._keyboard.release(resolved)

    def hotkey(self, keys: list[str]) -> None:
        resolved = [self._resolve_key(key) for key in keys]
        for key in resolved:
            self._keyboard.press(key)
        for key in reversed(resolved):
            self._keyboard.release(key)

    def type_text(self, text: str) -> None:
        self._keyboard.type(text)


def create_input_backend() -> InputBackend:
    try:
        return PynputInputBackend()
    except Exception:
        return RecordingInputBackend()
