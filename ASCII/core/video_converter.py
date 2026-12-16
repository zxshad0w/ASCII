"""Video to ASCII conversion logic."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Generator, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from .converter import (
    COLOR_CUSTOM,
    COLOR_ORIGINAL,
    DEFAULT_CHARS,
    DEFAULT_CUSTOM_COLOR,
    _image_object_to_ascii,
    ascii_string_to_image,
    convert_image_object,
    resolve_color_style,
)


def video_to_ascii_frames(
    video_path: str,
    width: int = 80,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
    max_frames: Optional[int] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Generator[str, None, None]:
    """
    Yield ASCII art strings for each frame of a video.

    Args:
        video_path: Path to video file.
        width: ASCII width in characters.
        chars: Character ramp.
        invert: Invert brightness mapping.
        max_frames: Limit number of frames (None = all).
        progress_callback: Optional callback(current_frame, total_frames).
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Не удалось открыть видео: {video_path}")

    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        if max_frames is not None:
            total = min(total, max_frames)

        frame_idx = 0
        while True:
            if max_frames is not None and frame_idx >= max_frames:
                break

            ret, frame = cap.read()
            if not ret:
                break

            # BGR -> RGB -> PIL
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(rgb)
            ascii_str = _image_object_to_ascii(pil_img, width, chars, invert)
            yield ascii_str

            frame_idx += 1
            if progress_callback and total > 0:
                progress_callback(frame_idx, total)
    finally:
        cap.release()


def process_video_to_ascii(
    video_path: str,
    output_path: str,
    width: int = 80,
    chars: str = DEFAULT_CHARS,
    invert: bool = False,
    font_size: int = 10,
    fps: Optional[float] = None,
    max_frames: Optional[int] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    color_mode: str = COLOR_CUSTOM,
    custom_color: Tuple[int, int, int] = DEFAULT_CUSTOM_COLOR,
) -> str:
    """
    Convert video to an ASCII-art video (MP4) and save it.

    ``color_mode`` is one of COLOR_ORIGINAL (colours taken from every frame),
    COLOR_MONO (white on black) or COLOR_CUSTOM (``custom_color``).

    Returns the path to the saved file.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Не удалось открыть видео: {video_path}")

    try:
        orig_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        out_fps = fps if fps is not None else orig_fps
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        if max_frames is not None:
            total = min(total, max_frames)

        # We need to know output size — generate first frame
        ret, frame = cap.read()
        if not ret:
            raise ValueError("Видео не содержит кадров")

        need_colors = color_mode == COLOR_ORIGINAL

        def render_frame(bgr_frame) -> Image.Image:
            rgb_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
            pil_frame = Image.fromarray(rgb_frame)
            text, src_colors = convert_image_object(
                pil_frame, width, chars, invert, with_colors=need_colors
            )
            colors, fg = resolve_color_style(color_mode, custom_color, src_colors)
            return ascii_string_to_image(
                text, font_size=font_size, fg_color=fg, colors=colors
            )

        first_img = render_frame(frame)
        h, w = first_img.height, first_img.width

        # Reset to beginning
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(output_path, fourcc, out_fps, (w, h))

        if not writer.isOpened():
            raise RuntimeError(f"Не удалось создать выходной файл: {output_path}")

        frame_idx = 0
        while True:
            if max_frames is not None and frame_idx >= max_frames:
                break

            ret, frame = cap.read()
            if not ret:
                break

            ascii_img = render_frame(frame)

            # Ensure size matches (font metrics can vary slightly)
            if ascii_img.size != (w, h):
                ascii_img = ascii_img.resize((w, h), Image.Resampling.NEAREST)

            bgr = cv2.cvtColor(np.array(ascii_img), cv2.COLOR_RGB2BGR)
            writer.write(bgr)

            frame_idx += 1
            if progress_callback and total > 0:
                progress_callback(frame_idx, total)

        writer.release()
        return output_path
    finally:
        cap.release()


def get_video_info(video_path: str) -> dict:
    """Return basic info about a video file."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Не удалось открыть видео: {video_path}")
    try:
        return {
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": cap.get(cv2.CAP_PROP_FPS) or 0.0,
            "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0,
            "duration_sec": (
                (int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0)
                / (cap.get(cv2.CAP_PROP_FPS) or 1.0)
            ),
        }
    finally:
        cap.release()
