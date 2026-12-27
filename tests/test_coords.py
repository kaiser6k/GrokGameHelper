import pytest

from grok_game_helper.coords import CoordError, ScreenSize, infer_normalized, resolve_point
from grok_game_helper.overlay import OverlayError, resolve_highlight


SCREEN = ScreenSize(1920, 1080)


def test_normalized_point_maps_to_pixels():
    x, y, normalized = resolve_point(0.5, 0.25, SCREEN, True)
    assert normalized is True
    assert x == 960
    assert y == 270


def test_pixel_point_stays_in_pixels():
    x, y, normalized = resolve_point(100, 200, SCREEN, False)
    assert normalized is False
    assert (x, y) == (100, 200)


def test_infer_normalized_when_values_are_fractions():
    assert infer_normalized([0.2, 0.8], None) is True
    assert infer_normalized([0.2, 40], None) is False


def test_rejects_out_of_range_normalized():
    with pytest.raises(CoordError):
        resolve_point(1.2, 0.2, SCREEN, True)


def test_rejects_offscreen_pixels():
    with pytest.raises(CoordError):
        resolve_point(1920, 10, SCREEN, False)


def test_circle_normalized_and_pixel_forms():
    norm = resolve_highlight({"type": "circle", "x": 0.5, "y": 0.5, "radius": 0.05}, SCREEN)
    assert norm["x"] == 960
    assert norm["radius"] > 1
    pix = resolve_highlight(
        {"type": "circle", "x": 40, "y": 50, "radius": 12, "normalized": False},
        SCREEN,
    )
    assert pix["x"] == 40
    assert pix["radius"] == 12


def test_box_requires_size():
    with pytest.raises(OverlayError):
        resolve_highlight({"type": "box", "x": 10, "y": 10, "normalized": False}, SCREEN)
