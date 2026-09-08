"""Grid thumbs: never decode ten originals in the UI thread."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .bottle import Bottle

STILL = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif"}
VIDEO = {".mp4", ".webm", ".mov", ".mkv"}


def ensure_thumb(bottle: Bottle, file_hash: str, ext: str, size: int = 256) -> Path | None:
    src = bottle.file_for(file_hash)
    if not src.is_file():
        return None
    dest = bottle.thumb_for(file_hash)
    if dest.is_file() and dest.stat().st_mtime >= src.stat().st_mtime:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    e = "." + ext.lower().lstrip(".")
    try:
        if e in VIDEO:
            _ffmpeg_poster(src, dest, size)
        else:
            _pil_or_magick(src, dest, size)
    except Exception:
        return None
    return dest if dest.is_file() else None


def _pil_or_magick(src: Path, dest: Path, size: int) -> None:
    try:
        from PIL import Image, ImageOps

        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((size, size))
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.save(dest, "JPEG", quality=80)
            return
    except Exception:
        pass
    subprocess.run(
        [
            "magick",
            str(src) + "[0]",
            "-auto-orient",
            "-thumbnail",
            f"{size}x{size}",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )


def _ffmpeg_poster(src: Path, dest: Path, size: int) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            "0.5",
            "-i",
            str(src),
            "-frames:v",
            "1",
            "-vf",
            f"scale={size}:{size}:force_original_aspect_ratio=decrease",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )
