"""Image to ASCII conversion logic."""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont


DEFAULT_CHARS = "@%#*+=-:. "

# Режимы цвета ASCII-вывода
COLOR_ORIGINAL = "original"  # цвет каждого символа берётся из исходного пикселя
COLOR_MONO = "mono"          # чёрно-белый: белые символы на чёрном фоне
COLOR_CUSTOM = "custom"      # один цвет, выбранный пользователем

MONO_COLOR: Tuple[int, int, int] = (255, 255, 255)
DEFAULT_CUSTOM_COLOR: Tuple[int, int, int] = (0, 255, 0)


# --------------------------------------------------------------------------- #
#  Изображение -> ASCII
# --------------------------------------------------------------------------- #

def image_to_ascii(
    image_path: str,
    width: int = 100,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
) -> str:
    """
    Convert an image file to ASCII art string.

    Args:
        image_path: Path to the image.
        width: Desired width in characters.
        chars: Character ramp from dark to light (or light to dark if inverted).
        invert: If True, reverse the character ramp.

    Returns:
        Multi-line ASCII art string.
    """
    return _convert_file(image_path, width, chars, invert, with_colors=False)[0]


def image_to_ascii_with_colors(
    image_path: str,
    width: int = 100,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
) -> Tuple[str, np.ndarray]:
    """
    Same as :func:`image_to_ascii`, but also returns the colour of every
    character: a uint8 array of shape (rows, cols, 3) with RGB values taken
    from the source image.
    """
    ascii_str, colors = _convert_file(image_path, width, chars, invert, with_colors=True)
    assert colors is not None
    return ascii_str, colors


def _convert_file(
    image_path: str,
    width: int,
    chars: str,
    invert: bool,
    with_colors: bool,
) -> Tuple[str, Optional[np.ndarray]]:
    if width <= 0:
        raise ValueError("Ширина должна быть больше нуля")

    if len(chars) < 2:
        raise ValueError("Набор символов должен содержать минимум 2 символа")

    if not image_path:
        raise ValueError("Путь к изображению не указан")

    try:
        with Image.open(image_path) as img:
            return convert_image_object(img, width, chars, invert, with_colors)
    except (FileNotFoundError, OSError) as e:
        raise ValueError(f"Не удалось открыть изображение: {e}") from e


def image_object_to_ascii(
    img: Image.Image,
    width: int = 100,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
) -> str:
    """Convert a PIL Image object to ASCII art string."""
    return _image_object_to_ascii(img, width, chars, invert)


def _image_object_to_ascii(
    img: Image.Image,
    width: int,
    chars: str,
    invert: bool,
) -> str:
    return convert_image_object(img, width, chars, invert, with_colors=False)[0]


def convert_image_object(
    img: Image.Image,
    width: int,
    chars: str,
    invert: bool,
    with_colors: bool = False,
) -> Tuple[str, Optional[np.ndarray]]:
    """
    Convert a PIL Image to ASCII.

    Returns (ascii_str, colors). ``colors`` is None unless ``with_colors`` is
    True; otherwise it is a uint8 array (rows, cols, 3) with the RGB colour of
    the source pixel behind every character.
    """
    if invert:
        chars = chars[::-1]

    # Convert to grayscale
    gray = img.convert("L")

    original_width, original_height = gray.size
    # Characters are taller than wide; compensate aspect ratio (~0.55)
    aspect_ratio = 0.55
    new_height = max(1, int(original_height / original_width * width * aspect_ratio))

    gray = gray.resize((width, new_height), Image.Resampling.LANCZOS)

    pixels = list(gray.getdata())
    n_chars = len(chars) - 1

    lines = []
    for y in range(new_height):
        line_chars = []
        for x in range(width):
            pixel = pixels[y * width + x]
            # Map 0-255 to character index
            idx = int(pixel / 255 * n_chars)
            line_chars.append(chars[idx])
        lines.append("".join(line_chars))

    colors = None
    if with_colors:
        rgb = img.convert("RGB").resize((width, new_height), Image.Resampling.LANCZOS)
        colors = np.array(rgb, dtype=np.uint8)  # (new_height, width, 3)

    return "\n".join(lines), colors


# --------------------------------------------------------------------------- #
#  Цвет
# --------------------------------------------------------------------------- #

def resolve_color_style(
    color_mode: str,
    custom_color: Tuple[int, int, int] = DEFAULT_CUSTOM_COLOR,
    source_colors: Optional[np.ndarray] = None,
) -> Tuple[Optional[np.ndarray], Tuple[int, int, int]]:
    """
    Translate a colour mode into what the renderers need.

    Returns ``(per_char_colors, fg_color)``:
      * COLOR_ORIGINAL -> (source_colors, <unused>)
      * COLOR_MONO     -> (None, white)
      * COLOR_CUSTOM   -> (None, custom_color)
    """
    if color_mode == COLOR_ORIGINAL:
        if source_colors is None:
            raise ValueError("Для режима «Оригинал» нужны цвета исходного изображения")
        return source_colors, MONO_COLOR
    if color_mode == COLOR_MONO:
        return None, MONO_COLOR
    if color_mode == COLOR_CUSTOM:
        r, g, b = custom_color
        return None, (int(r), int(g), int(b))
    raise ValueError(f"Неизвестный режим цвета: {color_mode!r}")


# --------------------------------------------------------------------------- #
#  ASCII -> изображение
# --------------------------------------------------------------------------- #

def image_to_ascii_image(
    image_path: str,
    width: int = 100,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
    font_size: int = 12,
    bg_color: Tuple[int, int, int] = (0, 0, 0),
    fg_color: Tuple[int, int, int] = (0, 255, 0),
) -> Image.Image:
    """
    Convert image to ASCII and render it as a new PIL Image
    (useful for previews and saving as PNG).
    """
    ascii_str = image_to_ascii(image_path, width, chars, invert)
    return ascii_string_to_image(ascii_str, font_size, bg_color, fg_color)


_FONT_CANDIDATES = (
    "DejaVuSansMono.ttf",
    "LiberationMono-Regular.ttf",
    "Courier New.ttf",
    "cour.ttf",
    "mono.ttf",
)


@lru_cache(maxsize=32)
def _load_font(font_size: int):
    """Try common monospaced fonts, fall back to the PIL default."""
    for name in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, font_size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=font_size)
    except TypeError:  # Pillow < 10.1 не принимает size
        return ImageFont.load_default()


@lru_cache(maxsize=32)
def _cell_size(font_size: int) -> Tuple[int, int]:
    """Size in pixels of one character cell."""
    font = _load_font(font_size)
    cell_w = max(1, math.ceil(font.getlength("M")))
    try:
        ascent, descent = font.getmetrics()
        cell_h = max(1, ascent + descent)
    except AttributeError:  # растровый шрифт без getmetrics
        bbox = font.getbbox("M")
        cell_h = max(1, bbox[3] - bbox[1] + 2)
    return cell_w, cell_h


@lru_cache(maxsize=2048)
def _glyph_mask(font_size: int, ch: str) -> np.ndarray:
    """Anti-aliased coverage (0..1) of one glyph inside its cell."""
    cell_w, cell_h = _cell_size(font_size)
    mask = Image.new("L", (cell_w, cell_h), 0)
    if ch != " ":
        ImageDraw.Draw(mask).text((0, 0), ch, font=_load_font(font_size), fill=255)
    return np.asarray(mask, dtype=np.float32) / 255.0


def ascii_string_to_image(
    ascii_str: str,
    font_size: int = 12,
    bg_color: Tuple[int, int, int] = (0, 0, 0),
    fg_color: Tuple[int, int, int] = (0, 255, 0),
    colors: Optional[np.ndarray] = None,
) -> Image.Image:
    """
    Render ASCII string into a monospaced image.

    Args:
        ascii_str: Text to draw.
        font_size: Font size in pixels.
        bg_color: Background colour.
        fg_color: Colour of all characters (used when ``colors`` is None).
        colors: Optional uint8 array (rows, cols, 3) with a separate colour
            for every character.
    """
    lines = ascii_str.splitlines()
    if not lines:
        return Image.new("RGB", (100, 100), bg_color)

    cell_w, cell_h = _cell_size(font_size)
    n_rows = len(lines)
    n_cols = max(len(line) for line in lines)

    if colors is not None:
        colors = np.asarray(colors)
        if (
            colors.ndim != 3
            or colors.shape[0] < n_rows
            or colors.shape[1] < n_cols
            or colors.shape[2] < 3
        ):
            raise ValueError("Размер массива цветов не совпадает с ASCII-текстом")

    margin = 10
    height = n_rows * cell_h + 2 * margin
    width = n_cols * cell_w + 2 * margin
    # Чётные размеры нужны некоторым видеокодекам
    height += height % 2
    width += width % 2

    canvas = np.empty((height, width, 3), dtype=np.uint8)
    canvas[:] = bg_color

    bg = np.array(bg_color, dtype=np.float32)
    fg = np.array(fg_color, dtype=np.float32)

    uniq = sorted(set("".join(lines)) | {" "})
    index = {ch: i for i, ch in enumerate(uniq)}
    stack = np.stack([_glyph_mask(font_size, ch) for ch in uniq])  # (U, cell_h, cell_w)

    for r, line in enumerate(lines):
        idx = np.fromiter(
            (index[c] for c in line.ljust(n_cols)), dtype=np.intp, count=n_cols
        )
        coverage = stack[idx][..., None]  # (cols, cell_h, cell_w, 1)
        if colors is None:
            band = bg + coverage * (fg - bg)
        else:
            row_colors = colors[r, :n_cols, :3].astype(np.float32)  # (cols, 3)
            band = bg + coverage * (row_colors[:, None, None, :] - bg)

        band = np.clip(band + 0.5, 0, 255).astype(np.uint8)  # (cols, cell_h, cell_w, 3)
        band = band.transpose(1, 0, 2, 3).reshape(cell_h, n_cols * cell_w, 3)

        y0 = margin + r * cell_h
        canvas[y0:y0 + cell_h, margin:margin + n_cols * cell_w] = band

    return Image.fromarray(canvas)
