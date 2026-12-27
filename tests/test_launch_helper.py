import importlib.util
import sys
from pathlib import Path


def test_launch_helper_guards_missing_stdio(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    path = Path(__file__).resolve().parents[1] / "launch_helper.py"
    spec = importlib.util.spec_from_file_location("launch_helper_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert sys.stdout is not None
    assert sys.stderr is not None
    assert hasattr(sys.stdout, "write")
    assert hasattr(sys.stderr, "write")
