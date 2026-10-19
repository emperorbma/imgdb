"""Open an imgdb bottle: directory + imgdb.ini + sqlite + hashed files."""

from __future__ import annotations

import sqlite3
from configparser import ConfigParser
from pathlib import Path

# Fallback when imgdb.local.ini is missing or has no bottles.known.
DEFAULT_KNOWN_BOTTLES = ("2d", "3d")
LOCAL_CONFIG_NAME = "imgdb.local.ini"
_SKIP_DIRS = frozenset({"source", "source.old", "In", "inst"})


def repo_root() -> Path:
    """Git / uv project root (directory that contains imgdb_app/)."""
    return Path(__file__).resolve().parents[1]


def local_config_path() -> Path:
    return repo_root() / LOCAL_CONFIG_NAME


def load_local_settings(path: Path | None = None) -> tuple[Path, tuple[str, ...]]:
    """Library root and prefer-listed bottle names from imgdb.local.ini.

    Missing file → parent of the repo and DEFAULT_KNOWN_BOTTLES.
    Empty bottles.known → prefer-list is empty (scan-only).
    """
    cfg_path = path if path is not None else local_config_path()
    root = repo_root().parent
    known: tuple[str, ...] = DEFAULT_KNOWN_BOTTLES
    if not cfg_path.is_file():
        return root.resolve(), known

    cp = ConfigParser(interpolation=None)
    cp.read(cfg_path, encoding="utf-8")
    if cp.has_option("library", "root"):
        raw_root = cp.get("library", "root").strip()
        if raw_root:
            root = Path(raw_root).expanduser()
    if cp.has_option("bottles", "known"):
        raw = cp.get("bottles", "known").strip()
        if raw:
            known = tuple(part.strip() for part in raw.split(",") if part.strip())
        else:
            known = ()
    return root.resolve(), known


def sqlite_path_for(base: Path) -> Path:
    """Where imgdb.sqlite would be if `base` were a bottle (ini or data/)."""
    base = base.resolve()
    ini = base / "imgdb.ini"
    data = base / "data"
    if ini.is_file():
        data_s, _images_s = _read_ini(ini)
        data = _resolve(base, data_s)
    return data / "imgdb.sqlite"


def is_bottle(base: Path) -> bool:
    return sqlite_path_for(base).is_file()


class Bottle:
    def __init__(self, base: Path):
        self.base = base.resolve()
        ini = self.base / "imgdb.ini"
        data, images = self.base / "data", self.base / "images"
        if ini.is_file():
            data_s, images_s = _read_ini(ini)
            data = _resolve(self.base, data_s)
            images = _resolve(self.base, images_s)
        self.data_dir = data
        self.images_dir = images
        self.thumbs_dir = self.base / "thumbs"
        self.db_path = self.data_dir / "imgdb.sqlite"
        if not self.db_path.is_file():
            raise FileNotFoundError(f"no sqlite at {self.db_path}")
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 5000")
        self._ensure_indexes()

    def close(self) -> None:
        self.conn.close()

    def _ensure_indexes(self) -> None:
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS image_tags_tag ON image_tags(tag_id)"
        )
        try:
            self.conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS images_hash ON images(hash)"
            )
        except sqlite3.OperationalError:
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS images_hash ON images(hash)"
            )
        self.conn.commit()

    def file_for(self, file_hash: str) -> Path:
        return self.images_dir / file_hash[:2] / file_hash

    def thumb_for(self, file_hash: str) -> Path:
        return self.thumbs_dir / file_hash[:2] / f"{file_hash}.jpg"


def _read_ini(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    data = images = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().lower()
        val = val.strip()
        if key == "data":
            data = val
        elif key == "images":
            images = val
    if not data:
        data = "data"
    if not images:
        images = "images"
    return data, images


def _resolve(base: Path, value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    return (base / p).resolve()


def library_root() -> Path:
    """Directory that contains bottles next to this git tree (`source/..`)."""
    root, _known = load_local_settings()
    return root


def discover_bottles(root: Path | None = None) -> list[Path]:
    lib_root, known = load_local_settings()
    root = (root if root is not None else lib_root).resolve()
    found: list[Path] = []
    seen: set[Path] = set()
    for name in known:
        p = (root / name).resolve()
        if (p / "imgdb.ini").is_file() or (p / "data" / "imgdb.sqlite").is_file():
            found.append(p)
            seen.add(p)
    if not root.is_dir():
        return found
    for p in sorted(root.iterdir()):
        if not p.is_dir() or p.name in _SKIP_DIRS:
            continue
        rp = p.resolve()
        if rp in seen:
            continue
        if (p / "imgdb.ini").is_file() and (p / "data" / "imgdb.sqlite").is_file():
            found.append(rp)
    return found
