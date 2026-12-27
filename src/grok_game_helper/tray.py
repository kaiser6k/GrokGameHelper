"""Tray menu labels, tooltips, and Windows system-tray wiring."""

from __future__ import annotations

import threading
from typing import Callable, Protocol

from grok_game_helper.state import MODE_CONTROL


MENU_OPEN = "Open Grok Game Helper"
MENU_ASK = "Ask for Help (Ctrl+Shift+G)"
MENU_CLEAR = "Clear Tips (Ctrl+Shift+X)"
MENU_STOP = "STOP — Back to Coach Only (F12)"
MENU_QUIT = "Quit"

TRAY_MENU_ITEMS = (MENU_OPEN, MENU_ASK, MENU_CLEAR, MENU_STOP, MENU_QUIT)

TOOLTIP_COACH = "Grok Game Helper — Coach Only"
TOOLTIP_CONTROL = "Grok Game Helper — Controls ON"

FIRST_HIDE_TITLE = "Grok Game Helper is still running"
FIRST_HIDE_MESSAGE = "Look for the icon by the clock. Click it to open the helper again."


def tray_tooltip(mode: str) -> str:
    if mode == MODE_CONTROL:
        return TOOLTIP_CONTROL
    return TOOLTIP_COACH


class TrayHost(Protocol):
    def tray_mode(self) -> str: ...
    def tray_show_window(self) -> None: ...
    def tray_toggle_window(self) -> None: ...
    def tray_ask_for_help(self) -> None: ...
    def tray_clear_tips(self) -> None: ...
    def tray_stop(self) -> None: ...
    def tray_quit(self) -> None: ...


class TrayController:
    """Plain tray actions that tests can drive without a real Windows tray."""

    def __init__(self, host: TrayHost) -> None:
        self.host = host

    def tooltip(self) -> str:
        return tray_tooltip(self.host.tray_mode())

    def menu_items(self) -> tuple[str, ...]:
        return TRAY_MENU_ITEMS

    def activate(self, item: str) -> None:
        actions: dict[str, Callable[[], None]] = {
            MENU_OPEN: self.host.tray_show_window,
            MENU_ASK: self.host.tray_ask_for_help,
            MENU_CLEAR: self.host.tray_clear_tips,
            MENU_STOP: self.host.tray_stop,
            MENU_QUIT: self.host.tray_quit,
        }
        action = actions.get(item)
        if action is None:
            raise KeyError(item)
        action()

    def left_click(self) -> None:
        self.host.tray_toggle_window()


class SystemTray:
    def __init__(self, controller: TrayController, image) -> None:
        self.controller = controller
        self.image = image
        self.icon = None
        self.available = False
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        try:
            import pystray
        except Exception:
            self.available = False
            return False

        menu = pystray.Menu(
            pystray.MenuItem("Show or hide", self._left_click, default=True, visible=False),
            pystray.MenuItem(MENU_OPEN, self._wrap(MENU_OPEN)),
            pystray.MenuItem(MENU_ASK, self._wrap(MENU_ASK)),
            pystray.MenuItem(MENU_CLEAR, self._wrap(MENU_CLEAR)),
            pystray.MenuItem(MENU_STOP, self._wrap(MENU_STOP)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(MENU_QUIT, self._wrap(MENU_QUIT)),
        )
        self.icon = pystray.Icon(
            "grok_game_helper",
            self.image,
            self.controller.tooltip(),
            menu,
        )
        try:
            run_detached = getattr(self.icon, "run_detached", None)
            if callable(run_detached):
                run_detached()
            else:
                self._thread = threading.Thread(target=self.icon.run, name="grok-helper-tray", daemon=True)
                self._thread.start()
            self.available = True
            return True
        except Exception:
            self.available = False
            self.icon = None
            return False

    def update_tooltip(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.title = self.controller.tooltip()
        except Exception:
            pass

    def notify_first_hide(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.notify(FIRST_HIDE_MESSAGE, FIRST_HIDE_TITLE)
        except Exception:
            pass

    def stop(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.stop()
        except Exception:
            pass
        self.icon = None
        self.available = False

    def _left_click(self, _icon=None, _item=None) -> None:
        self.controller.left_click()

    def _wrap(self, item: str) -> Callable:
        def handler(_icon=None, _menu_item=None) -> None:
            self.controller.activate(item)

        return handler
