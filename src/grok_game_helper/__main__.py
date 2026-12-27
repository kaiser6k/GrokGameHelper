"""Start Grok Game Helper."""

from __future__ import annotations

import argparse
import sys
import time

from grok_game_helper.bridge import start_bridge_server
from grok_game_helper.runtime import HelperRuntime
from grok_game_helper.windows_info import enable_windows_dpi_awareness


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Grok Game Helper")
    parser.add_argument("--headless", action="store_true", help="Start only the local helper link, with no window.")
    return parser.parse_args(argv)


def _show_startup_error(exc: Exception) -> None:
    message = "The helper window could not open.\n\n" + str(exc)
    if getattr(sys, "frozen", False) or sys.platform == "win32":
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Grok Game Helper", message)
            root.destroy()
            return
        except Exception:
            pass
    print("The helper window could not open.")
    print(exc)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    enable_windows_dpi_awareness()
    runtime = HelperRuntime()
    start_bridge_server(runtime)

    if args.headless:
        runtime.state.set_bridge_status(True, "Ready")
        print("Grok Game Helper is running in Coach Only mode.")
        print(f"Helper link: http://{runtime.settings['bind_host']}:{runtime.settings['bridge_port']}")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            runtime.emergency_stop()
            return 0

    try:
        from grok_game_helper.icon import ensure_icon
        from grok_game_helper.ui import CompanionApp

        ensure_icon()
    except Exception as exc:
        _show_startup_error(exc)
        return 1

    app = CompanionApp(runtime)
    app.start()
    runtime.emergency_stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
