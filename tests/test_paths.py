import sys
from pathlib import Path

from grok_game_helper.icon import generate_icon
from grok_game_helper.paths import app_dir, icon_candidates, resolve_icon_path, resource_path, resource_root, source_root


def test_source_resource_root_is_project_folder():
    assert resource_root() == source_root()
    assert resource_path("assets", "grok_game_helper.ico").name == "grok_game_helper.ico"


def test_frozen_paths_use_meipass_and_exe_folder(tmp_path, monkeypatch):
    exe_dir = tmp_path / "app"
    bundle = tmp_path / "bundle"
    exe_dir.mkdir()
    bundle.mkdir()
    fake_exe = exe_dir / "GrokGameHelper.exe"
    fake_exe.write_bytes(b"exe")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))

    assert resource_root() == bundle
    assert app_dir() == exe_dir
    assert resource_path("assets", "grok_game_helper.ico") == bundle / "assets" / "grok_game_helper.ico"


def test_resolve_icon_from_frozen_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    assets = bundle / "assets"
    assets.mkdir(parents=True)
    icon = generate_icon(assets / "grok_game_helper.ico")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "GrokGameHelper.exe"))

    assert resolve_icon_path() == icon
    assert icon in icon_candidates()


def test_resolve_icon_from_source_assets():
    icon = source_root() / "assets" / "grok_game_helper.ico"
    generate_icon(icon)
    assert resolve_icon_path() == icon
    assert Path(icon).is_file()
