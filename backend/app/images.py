"""Small image helpers shared by the upload routes."""

from __future__ import annotations

import io

from PIL import Image


def dimensions(data: bytes) -> tuple[int, int]:
    """Width and height, for the clean-result message."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.size
    except (OSError, ValueError):
        return (0, 0)
