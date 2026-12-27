"""Turn overlay and click positions into safe on-screen pixels."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


class CoordError(ValueError):
    """Raised when a position is missing, invalid, or off the screen."""


@dataclass(frozen=True)
class ScreenSize:
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise CoordError("Screen size must be positive.")


def as_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CoordError(f"{name} must be a number.")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise CoordError(f"{name} must be a real number.")
    return number


def infer_normalized(values: Iterable[float], explicit: bool | None) -> bool:
    if explicit is not None:
        if not isinstance(explicit, bool):
            raise CoordError("normalized must be true or false.")
        return explicit
    numbers = list(values)
    if not numbers:
        return False
    return all(0.0 <= value <= 1.0 for value in numbers)


def to_pixel_x(value: Any, screen: ScreenSize, normalized: bool) -> int:
    number = as_number(value, "x")
    if normalized:
        if not 0.0 <= number <= 1.0:
            raise CoordError("Normalized x must be between 0 and 1.")
        return int(round(number * (screen.width - 1)))
    pixel = int(round(number))
    if not 0 <= pixel < screen.width:
        raise CoordError("x is outside the screen.")
    return pixel


def to_pixel_y(value: Any, screen: ScreenSize, normalized: bool) -> int:
    number = as_number(value, "y")
    if normalized:
        if not 0.0 <= number <= 1.0:
            raise CoordError("Normalized y must be between 0 and 1.")
        return int(round(number * (screen.height - 1)))
    pixel = int(round(number))
    if not 0 <= pixel < screen.height:
        raise CoordError("y is outside the screen.")
    return pixel


def to_pixel_span(value: Any, axis_size: int, normalized: bool, name: str) -> int:
    number = as_number(value, name)
    if number < 0:
        raise CoordError(f"{name} must be zero or more.")
    if normalized:
        if number > 1.0:
            raise CoordError(f"Normalized {name} must be between 0 and 1.")
        return max(1, int(round(number * axis_size)))
    pixel = int(round(number))
    if pixel <= 0:
        raise CoordError(f"{name} must be at least 1 pixel.")
    if pixel > axis_size:
        raise CoordError(f"{name} is larger than the screen.")
    return pixel


def resolve_point(
    x: Any,
    y: Any,
    screen: ScreenSize,
    normalized: bool | None = None,
) -> tuple[int, int, bool]:
    x_num = as_number(x, "x")
    y_num = as_number(y, "y")
    use_normalized = infer_normalized((x_num, y_num), normalized)
    return (
        to_pixel_x(x_num, screen, use_normalized),
        to_pixel_y(y_num, screen, use_normalized),
        use_normalized,
    )
