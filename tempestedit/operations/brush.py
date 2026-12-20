"""Painted areas. A stroke is [width, x, y, x, y, ...], with everything in parts of the picture."""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw

from tempestedit.core.errors import ProcessingError

MAX_STROKES = 500
_MAX_POINTS = 20_000


def clean(strokes: Any) -> list[list[float]]:
    result = []
    try:
        for stroke in strokes or []:
            width, *points = (float(value) for value in stroke)
            if not 0 < width <= 1 or len(points) < 2 or len(points) % 2:
                raise ValueError
            result.append([width, *(min(1.5, max(-0.5, value)) for value in points)])
    except (TypeError, ValueError):
        raise ProcessingError("The painted area is not valid") from None
    if len(result) > MAX_STROKES or sum(map(len, result)) > 2 * _MAX_POINTS:
        raise ProcessingError("The painted area has too many strokes")
    return result


def mask(strokes: list[list[float]], size: tuple[int, int]) -> Image.Image:
    """255 where something was painted. The width of a stroke is a part of the width of the picture."""
    image = Image.new("L", size)
    draw = ImageDraw.Draw(image)
    for width, *points in strokes:
        thick = max(1.0, width * size[0])
        places = [(x * size[0], y * size[1]) for x, y in zip(points[::2], points[1::2])]
        if len(places) > 1:
            draw.line(places, 255, round(thick))
        if thick > 2:  # round ends and corners
            for x, y in places:
                draw.ellipse((x - thick / 2, y - thick / 2, x + thick / 2, y + thick / 2), 255)
        elif len(places) == 1:
            draw.point(places, 255)
    return image
