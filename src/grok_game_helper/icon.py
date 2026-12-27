"""Draw the helper icon with Pillow so the app never depends on a missing file."""

from __future__ import annotations

from pathlib import Path

from grok_game_helper.paths import ICON_NAME, app_dir, resolve_icon_path, source_root


ICO_SIZES = (16, 32, 48, 64, 256)


def draw_icon_image(size: int = 256):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = max(1, size // 16)
    radius = max(3, size // 5)

    draw.rounded_rectangle(
        (pad, pad, size - pad - 1, size - pad - 1),
        radius=radius,
        fill=(47, 111, 237, 255),
    )

    inner = pad + max(2, size // 10)
    draw.rounded_rectangle(
        (inner, inner, size - inner - 1, size - inner - 1),
        radius=max(2, radius - 2),
        fill=(255, 248, 240, 255),
    )

    # Simple friendly face / helper mark that stays readable in the tray.
    eye_r = max(1, size // 16)
    eye_y = size // 2 - size // 12
    left_x = size // 2 - size // 7
    right_x = size // 2 + size // 7
    draw.ellipse((left_x - eye_r, eye_y - eye_r, left_x + eye_r, eye_y + eye_r), fill=(44, 36, 22, 255))
    draw.ellipse((right_x - eye_r, eye_y - eye_r, right_x + eye_r, eye_y + eye_r), fill=(44, 36, 22, 255))

    smile_box = (
        size // 2 - size // 6,
        size // 2 - size // 18,
        size // 2 + size // 6,
        size // 2 + size // 5,
    )
    draw.arc(smile_box, start=20, end=160, fill=(44, 36, 22, 255), width=max(1, size // 18))

    badge_r = max(2, size // 9)
    badge_c = size - pad - badge_r - max(1, size // 32)
    draw.ellipse(
        (badge_c - badge_r, badge_c - badge_r, badge_c + badge_r, badge_c + badge_r),
        fill=(255, 213, 74, 255),
    )
    return image


def generate_icon(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    images = [draw_icon_image(size) for size in ICO_SIZES]
    images[-1].save(
        path,
        format="ICO",
        sizes=[(size, size) for size in ICO_SIZES],
        append_images=images[:-1],
    )
    return path


def ensure_icon(path: Path | None = None) -> Path:
    existing = resolve_icon_path()
    if path is None and existing is not None:
        return existing
    target = path or (source_root() / "assets" / ICON_NAME)
    if target.is_file():
        return target
    try:
        return generate_icon(target)
    except OSError:
        fallback = app_dir() / "assets" / ICON_NAME
        return generate_icon(fallback)


def load_tray_image():
    from PIL import Image

    icon_path = ensure_icon()
    image = Image.open(icon_path)
    image.load()
    return image.convert("RGBA")
