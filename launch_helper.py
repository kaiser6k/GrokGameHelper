"""PyInstaller entry point for Grok Game Helper."""

import os
import sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from grok_game_helper.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main())
