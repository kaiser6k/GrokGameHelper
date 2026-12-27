from grok_game_helper.state import MODE_COACH, MODE_CONTROL
from grok_game_helper.tray import (
    MENU_ASK,
    MENU_CLEAR,
    MENU_OPEN,
    MENU_QUIT,
    MENU_STOP,
    TOOLTIP_COACH,
    TOOLTIP_CONTROL,
    TRAY_MENU_ITEMS,
    TrayController,
    tray_tooltip,
)


class FakeHost:
    def __init__(self) -> None:
        self.mode = MODE_COACH
        self.visible = True
        self.calls: list[str] = []

    def tray_mode(self) -> str:
        return self.mode

    def tray_show_window(self) -> None:
        self.visible = True
        self.calls.append("show")

    def tray_toggle_window(self) -> None:
        self.visible = not self.visible
        self.calls.append("toggle")

    def tray_ask_for_help(self) -> None:
        self.calls.append("ask")

    def tray_clear_tips(self) -> None:
        self.calls.append("clear")

    def tray_stop(self) -> None:
        self.mode = MODE_COACH
        self.calls.append("stop")

    def tray_quit(self) -> None:
        self.calls.append("quit")


def test_tray_menu_uses_plain_english_items():
    assert TRAY_MENU_ITEMS == (
        "Open Grok Game Helper",
        "Ask for Help (Ctrl+Shift+G)",
        "Clear Tips (Ctrl+Shift+X)",
        "STOP — Back to Coach Only (F12)",
        "Quit",
    )


def test_tray_tooltip_follows_mode():
    assert tray_tooltip(MODE_COACH) == TOOLTIP_COACH
    assert tray_tooltip(MODE_CONTROL) == TOOLTIP_CONTROL
    assert tray_tooltip(MODE_COACH) == "Grok Game Helper — Coach Only"
    assert tray_tooltip(MODE_CONTROL) == "Grok Game Helper — Controls ON"


def test_tray_controller_menu_and_left_click():
    host = FakeHost()
    tray = TrayController(host)
    assert tray.menu_items() == TRAY_MENU_ITEMS
    assert tray.tooltip() == TOOLTIP_COACH

    tray.left_click()
    assert host.visible is False
    tray.activate(MENU_OPEN)
    assert host.visible is True
    tray.activate(MENU_ASK)
    tray.activate(MENU_CLEAR)
    tray.activate(MENU_STOP)
    tray.activate(MENU_QUIT)
    assert host.calls == ["toggle", "show", "ask", "clear", "stop", "quit"]


def test_tray_stop_returns_tooltip_to_coach_only():
    host = FakeHost()
    host.mode = MODE_CONTROL
    tray = TrayController(host)
    assert tray.tooltip() == TOOLTIP_CONTROL
    tray.activate(MENU_STOP)
    assert host.mode == MODE_COACH
    assert tray.tooltip() == TOOLTIP_COACH


def test_runtime_mode_updates_tray_tooltip(runtime):
    class RuntimeHost(FakeHost):
        def tray_mode(self) -> str:
            return runtime.state.snapshot()["mode"]

        def tray_stop(self) -> None:
            runtime.emergency_stop()
            self.calls.append("stop")

    host = RuntimeHost()
    tray = TrayController(host)
    assert tray.tooltip() == TOOLTIP_COACH
    runtime.enable_control()
    assert tray.tooltip() == TOOLTIP_CONTROL
    tray.activate(MENU_STOP)
    assert runtime.state.mode == MODE_COACH
    assert tray.tooltip() == TOOLTIP_COACH
