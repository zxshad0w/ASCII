"""Helper functions for file handling, saving and preview scaling."""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Tuple

from PIL import Image


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tiff", ".tif"}
VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".wmv", ".flv", ".m4v"}


def get_supported_image_extensions() -> set[str]:
    return IMAGE_EXTENSIONS.copy()


def get_supported_video_extensions() -> set[str]:
    return VIDEO_EXTENSIONS.copy()


def is_image_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def is_video_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def save_ascii_text(ascii_str: str, output_path: str | Path) -> Path:
    """Save ASCII art as a plain text file."""
    path = Path(output_path)
    path.write_text(ascii_str, encoding="utf-8")
    return path


def save_ascii_image(img: Image.Image, output_path: str | Path) -> Path:
    """Save a rendered ASCII image (PNG recommended)."""
    path = Path(output_path)
    img.save(path)
    return path


def scale_image_for_preview(
    img: Image.Image,
    max_size: Tuple[int, int] = (640, 480),
) -> Image.Image:
    """
    Scale image down (preserving aspect ratio) so it fits inside max_size.
    Does not enlarge images that are already smaller.
    """
    img = img.copy()
    img.thumbnail(max_size, Image.Resampling.LANCZOS)
    return img


def ascii_to_html(ascii_str: str, colors) -> str:
    """
    Build HTML for a rich-text widget where every character has the colour of
    its source pixel.

    Args:
        ascii_str: ASCII art, lines separated by "\\n".
        colors: array (rows, cols, 3) of RGB values, one per character.

    Neighbouring characters of the same colour share a single <span>;
    spaces are invisible, so they never start a new span.
    """
    out_lines = []
    for y, line in enumerate(ascii_str.split("\n")):
        row = colors[y].tolist()
        parts = []
        run: list[str] = []
        run_hex: str | None = None

        def flush() -> None:
            if run:
                parts.append(
                    f'<span style="color:{run_hex}">{escape("".join(run), quote=False)}</span>'
                )

        for x, ch in enumerate(line):
            if ch == " " and run_hex is not None:
                run.append(ch)
                continue
            hx = "#%02x%02x%02x" % tuple(row[x])
            if hx != run_hex:
                flush()
                run = []
                run_hex = hx
            run.append(ch)
        flush()
        out_lines.append("".join(parts))

    return '<pre style="margin-top:0; margin-bottom:0;">' + "\n".join(out_lines) + "</pre>"
