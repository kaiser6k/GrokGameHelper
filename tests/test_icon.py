from PIL import Image

from grok_game_helper.icon import ICO_SIZES, draw_icon_image, generate_icon


def test_draw_icon_image_has_expected_size():
    image = draw_icon_image(64)
    assert image.size == (64, 64)
    assert image.mode == "RGBA"


def test_generate_icon_writes_multi_size_ico(tmp_path):
    path = generate_icon(tmp_path / "grok_game_helper.ico")
    assert path.is_file()
    with Image.open(path) as image:
        assert image.format == "ICO"
        sizes = image.info.get("sizes") or {image.size}
        for size in ICO_SIZES:
            assert (size, size) in sizes or image.size == (size, size)


def test_ensure_icon_creates_asset_when_missing(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    target = assets / "grok_game_helper.ico"
    monkeypatch.setattr("grok_game_helper.icon.resolve_icon_path", lambda: None)
    monkeypatch.setattr("grok_game_helper.icon.source_root", lambda: tmp_path)
    from grok_game_helper.icon import ensure_icon

    created = ensure_icon()
    assert created == target
    assert target.is_file()
