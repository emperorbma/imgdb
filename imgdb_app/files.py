"""Add / replace / export hashed files. MD5 must match Lazarus MD5Print(MD5File)."""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .bottle import Bottle


def file_md5(path: Path) -> str:
    """Lowercase 32-char hex, same as FPC MD5Print(MD5File)."""
    digest = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception:
        return 0, 0


def _exif_value_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        if not value:
            return None
        try:
            text = value.decode("utf-8", errors="replace").strip("\x00").strip()
        except Exception:
            text = ""
        if text and text.isprintable():
            return text
        return value.hex()
    if isinstance(value, (list, tuple)):
        parts = [_exif_value_text(v) for v in value]
        parts = [p for p in parts if p]
        return ", ".join(parts) if parts else None
    text = str(value).strip()
    return text or None


def read_exif(path: Path) -> list[tuple[str, str]]:
    """Return ``(tag, value)`` pairs from the file when EXIF is present."""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        from PIL import Image
        from PIL.ExifTags import TAGS
    except Exception:
        return []
    try:
        with Image.open(path) as im:
            raw = getattr(im, "getexif", lambda: None)()
            if not raw:
                return []
            rows: list[tuple[str, str]] = []
            seen: set[str] = set()
            for tag_id, value in raw.items():
                name = TAGS.get(tag_id, f"Tag {tag_id}")
                text = _exif_value_text(value)
                if text is None:
                    continue
                # Skip bulky maker blobs and duplicates.
                if name in ("MakerNote", "PrintImageMatching", "UserComment") and len(
                    text
                ) > 120:
                    text = f"({len(text)} chars)"
                key = name
                if key in seen:
                    continue
                seen.add(key)
                rows.append((name, text))
            rows.sort(key=lambda r: r[0].lower())
            return rows
    except Exception:
        return []


def ext_of(path: Path) -> str:
    return path.suffix.lstrip(".").lower()[:8]


def find_hash(bottle: Bottle, file_hash: str) -> int | None:
    row = bottle.conn.execute(
        "SELECT image_id FROM images WHERE hash=?", (file_hash,)
    ).fetchone()
    return int(row[0]) if row else None


def open_external(path: Path) -> None:
    """Open in the desktop handler (xdg-open / default app)."""
    from PyQt5.QtCore import QUrl
    from PyQt5.QtGui import QDesktopServices

    path = path.resolve()
    if not path.exists():
        raise FileNotFoundError(path)
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        raise RuntimeError(f"could not open {path}")


def get_image(bottle: Bottle, image_id: int) -> dict | None:
    row = bottle.conn.execute(
        """
        SELECT image_id, hash, ext, filename, width, height, filesize, rating_id
        FROM images WHERE image_id=?
        """,
        (image_id,),
    ).fetchone()
    return dict(row) if row else None


@dataclass
class DuplicateHash(Exception):
    image_id: int
    file_hash: str

    def __str__(self) -> str:
        return f"hash {self.file_hash} already exists as image_id {self.image_id}"


def add_image(bottle: Bottle, src: Path, user_id: int = 2) -> int:
    src = src.resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    file_hash = file_md5(src)
    existing = find_hash(bottle, file_hash)
    if existing is not None:
        raise DuplicateHash(existing, file_hash)
    dest = bottle.file_for(file_hash)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.resolve() != src:
        shutil.copy2(src, dest)
    width, height = image_size(src)
    ext = ext_of(src)
    posted = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = bottle.conn.execute(
        """
        INSERT INTO images (
            user_id, user_ip, filename, filesize, hash, ext,
            width, height, posted, locked, has_children, rating_id
        ) VALUES (?, '127.0.0.1', ?, ?, ?, ?, ?, ?, ?, 'N', 0, 1)
        """,
        (user_id, src.name, src.stat().st_size, file_hash, ext, width, height, posted),
    )
    bottle.conn.commit()
    new_id = int(cur.lastrowid)
    found = find_hash(bottle, file_hash)
    if found != new_id:
        raise RuntimeError(f"hash {file_hash} missing after insert")
    return new_id


def set_image_rating(bottle: Bottle, image_id: int, rating_id: int) -> None:
    cur = bottle.conn.execute(
        "UPDATE images SET rating_id=? WHERE image_id=?",
        (int(rating_id), int(image_id)),
    )
    if cur.rowcount == 0:
        raise KeyError(f"image_id {image_id} not in bottle")
    bottle.conn.commit()


def replace_image(bottle: Bottle, image_id: int, src: Path, user_id: int = 2) -> str:
    src = src.resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    row = bottle.conn.execute(
        "SELECT hash FROM images WHERE image_id=?", (image_id,)
    ).fetchone()
    if row is None:
        raise KeyError(f"image_id {image_id} not in bottle")
    old_hash = row[0]
    new_hash = file_md5(src)
    other = find_hash(bottle, new_hash)
    if other is not None:
        if other == image_id:
            raise DuplicateHash(image_id, new_hash)
        raise DuplicateHash(other, new_hash)
    old_path = bottle.file_for(old_hash)
    dest = bottle.file_for(new_hash)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.resolve() != src:
        shutil.copy2(src, dest)
    if old_path.is_file() and old_path.resolve() != dest.resolve():
        old_path.unlink()
    width, height = image_size(src)
    ext = ext_of(src)
    posted = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    bottle.conn.execute(
        """
        UPDATE images SET
            user_id=?, user_ip='127.0.0.1', filename=?, filesize=?,
            hash=?, ext=?, width=?, height=?, posted=?
        WHERE image_id=?
        """,
        (
            user_id,
            src.name,
            src.stat().st_size,
            new_hash,
            ext,
            width,
            height,
            posted,
            image_id,
        ),
    )
    bottle.conn.commit()
    thumb = bottle.thumb_for(old_hash)
    if thumb.is_file():
        thumb.unlink()
    return new_hash


def export_suggested_name(rec: dict) -> str:
    """Filename for Save File: the stored name when it already ends in ``.ext``.

    Older rows may hold a name cut at 64 characters, which drops the extension.
    Those still get ``.ext`` appended.
    """
    ext = str(rec.get("ext") or "bin").lstrip(".").lower() or "bin"
    raw = str(rec.get("filename") or "").strip()
    iid = rec.get("image_id")
    fallback = f"image_{iid}" if iid is not None else "image"
    if not raw:
        return f"{fallback}.{ext}"
    name = Path(raw).name
    suffix = Path(name).suffix.lstrip(".").lower()
    if suffix == ext:
        stem = Path(name).stem
    else:
        # Truncated or extensionless catalog name — keep it as the stem.
        stem = name.rstrip(".")
    stem = stem.strip() or fallback
    return f"{stem}.{ext}"


def export_suggested_path(rec: dict, directory: Path | None = None) -> Path:
    """Default Save File path under ``directory`` (session last dir or ``$HOME``)."""
    from .session_dirs import session_browse_dir

    base = session_browse_dir() if directory is None else Path(directory)
    return base.expanduser() / export_suggested_name(rec)


def export_image(bottle: Bottle, image_id: int, dest: Path) -> Path:
    rec = get_image(bottle, image_id)
    if rec is None:
        raise KeyError(f"image_id {image_id} not in bottle")
    src = bottle.file_for(rec["hash"])
    if not src.is_file():
        raise FileNotFoundError(src)
    dest = dest.expanduser()
    if not dest.is_absolute():
        dest = (Path.home() / dest).resolve()
    else:
        dest = dest.resolve()
    if dest.suffix == "":
        dest = dest.with_suffix("." + str(rec["ext"]).lstrip("."))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest
