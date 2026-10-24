"""Open an imgdb bottle: directory + imgdb.ini + sqlite + hashed files."""

from __future__ import annotations

import os
import re
import sqlite3
from configparser import ConfigParser
from pathlib import Path

# Fallback when imgdb.local.ini is missing or has no bottles.known.
DEFAULT_KNOWN_BOTTLES = ("2d", "3d")
LOCAL_CONFIG_NAME = "imgdb.local.ini"
ENV_LOCAL_CONFIG = "IMGDB_LOCAL_CONFIG"
ENV_LIBRARY_ROOT = "IMGDB_LIBRARY_ROOT"
_SKIP_DIRS = frozenset({"source", "source.old", "In", "inst"})
_SCHEMA_PATH = Path(__file__).with_name("schema.sql")
_BOTTLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def repo_root() -> Path:
    """Git / uv project root (directory that contains imgdb_app/)."""
    return Path(__file__).resolve().parents[1]


def local_config_candidates() -> list[Path]:
    """Places we look for imgdb.local.ini (first existing file wins on read)."""
    found: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        rp = p.expanduser()
        try:
            rp = rp.resolve()
        except OSError:
            rp = rp.absolute()
        if rp in seen:
            return
        seen.add(rp)
        found.append(rp)

    env = os.environ.get(ENV_LOCAL_CONFIG, "").strip()
    if env:
        _add(Path(env))
    # Prefer beside the git tree (…/imgdb/imgdb.local.ini) over source/, so an
    # accidental repo copy does not hide the real library config.
    _add(repo_root().parent / LOCAL_CONFIG_NAME)
    _add(repo_root() / LOCAL_CONFIG_NAME)
    return found


def local_config_path() -> Path:
    """Config file to read/write: existing candidate, else beside the git tree."""
    for path in local_config_candidates():
        if path.is_file():
            return path
    return repo_root().parent / LOCAL_CONFIG_NAME


def load_local_settings(path: Path | None = None) -> tuple[Path, tuple[str, ...]]:
    """Library root and prefer-listed bottle entries from imgdb.local.ini.

    Search order for the config file (unless ``path`` is passed):
    ``IMGDB_LOCAL_CONFIG``, ``<repo>/../imgdb.local.ini``, ``<repo>/imgdb.local.ini``.

    ``IMGDB_LIBRARY_ROOT`` overrides ``[library] root=`` when set.

    Missing file → parent of the repo and DEFAULT_KNOWN_BOTTLES.
    Empty bottles.known → prefer-list is empty (scan-only).
    Entries are either names under the library root or absolute paths.
    """
    cfg_path = path if path is not None else local_config_path()
    root = repo_root().parent
    known: tuple[str, ...] = DEFAULT_KNOWN_BOTTLES
    if cfg_path.is_file():
        cp = ConfigParser(interpolation=None)
        cp.read(cfg_path, encoding="utf-8")
        if cp.has_option("library", "root"):
            raw_root = cp.get("library", "root").strip()
            if raw_root:
                root = Path(raw_root).expanduser()
        if cp.has_option("bottles", "known"):
            raw = cp.get("bottles", "known").strip()
            if raw:
                known = tuple(
                    part.strip() for part in raw.split(",") if part.strip()
                )
            else:
                known = ()

    env_root = os.environ.get(ENV_LIBRARY_ROOT, "").strip()
    if env_root:
        root = Path(env_root).expanduser()
    return root.resolve(), known


def save_local_settings(
    root: Path,
    known: tuple[str, ...] | list[str],
    path: Path | None = None,
) -> Path:
    """Write imgdb.local.ini (gitignored) with library root and known list."""
    cfg_path = path if path is not None else local_config_path()
    cp = ConfigParser(interpolation=None)
    if cfg_path.is_file():
        cp.read(cfg_path, encoding="utf-8")
    if not cp.has_section("library"):
        cp.add_section("library")
    if not cp.has_section("bottles"):
        cp.add_section("bottles")
    cp.set("library", "root", str(Path(root).expanduser().resolve()))
    cp.set("bottles", "known", ", ".join(str(k) for k in known))
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    with cfg_path.open("w", encoding="utf-8") as fh:
        fh.write(
            "# Local imgdb settings (gitignored). See imgdb.local.example.ini.\n\n"
        )
        cp.write(fh)
    return cfg_path


def resolve_known_entry(entry: str, root: Path) -> Path:
    """Resolve a known-list entry to a directory path."""
    p = Path(entry).expanduser()
    if p.is_absolute():
        return p.resolve()
    return (Path(root) / entry).resolve()


def resolve_known_bottle(entry: str, root: Path) -> Path | None:
    """Resolve a prefer-listed bottle, remapping stale absolute paths by name.

    Tries the entry as written, then ``<library-root>/<basename>`` so a known
    list like ``/old/imgdb/2d`` still finds ``<new-root>/2d`` after a root change.
    """
    primary = resolve_known_entry(entry, root)
    candidates = [primary]
    name = Path(entry).expanduser().name
    if name and name not in (".", ".."):
        alt = (Path(root) / name).resolve()
        if alt not in candidates:
            candidates.append(alt)
    for path in candidates:
        if is_bottle(path):
            return path
    return None


def known_entry_for(path: Path, root: Path | None = None) -> str:
    """Prefer a single name under library root; otherwise an absolute path."""
    path = path.resolve()
    lib = (root if root is not None else library_root()).resolve()
    try:
        rel = path.relative_to(lib)
    except ValueError:
        return str(path)
    if len(rel.parts) == 1:
        return rel.parts[0]
    return str(path)


def add_bottle_from_path(
    path: Path,
    *,
    config_path: Path | None = None,
) -> Path:
    """Register an existing bottle directory in imgdb.local.ini and return it."""
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise NotADirectoryError(path)
    if not is_bottle(path):
        raise ValueError(f"not a bottle (need imgdb.ini + sqlite): {path}")

    cfg_path = config_path if config_path is not None else local_config_path()
    root, known = load_local_settings(cfg_path)
    entry = known_entry_for(path, root)
    resolved_known = {resolve_known_entry(k, root) for k in known}
    if path in resolved_known:
        return path

    save_local_settings(root, list(known) + [entry], cfg_path)
    return path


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
            cfg = local_config_path()
            raise FileNotFoundError(
                f"no sqlite at {self.db_path} "
                f"(bottle base {self.base}; library root {library_root()}; "
                f"config {cfg}{' (missing)' if not cfg.is_file() else ''})"
            )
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
    """Configured base directory that contains bottle folders.

    From imgdb.local.ini ``[library] root=``. When unset, defaults to the
    parent of this git tree (the classic ``…/imgdb/source`` → ``…/imgdb`` layout).
    Relative ``bottles.known`` names resolve against this path.
    """
    root, _known = load_local_settings()
    return root


def set_library_root(
    path: Path,
    *,
    config_path: Path | None = None,
) -> Path:
    """Set the library base path in imgdb.local.ini; keep the known list."""
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise NotADirectoryError(path)
    cfg_path = config_path if config_path is not None else local_config_path()
    _old_root, known = load_local_settings(cfg_path)
    save_local_settings(path, known, cfg_path)
    return path


def discover_bottles(root: Path | None = None) -> list[Path]:
    lib_root, known = load_local_settings()
    root = (root if root is not None else lib_root).resolve()
    found: list[Path] = []
    seen: set[Path] = set()
    for entry in known:
        p = resolve_known_bottle(entry, root)
        if p is None or p in seen:
            continue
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
        if is_bottle(rp):
            found.append(rp)
    return found


def schema_sql() -> str:
    return _SCHEMA_PATH.read_text(encoding="utf-8")


def validate_bottle_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise ValueError("empty bottle name")
    if name in _SKIP_DIRS or name.lower() == "source":
        raise ValueError(f"reserved bottle name: {name}")
    if not _BOTTLE_NAME_RE.match(name):
        raise ValueError(
            "bottle name must start with a letter or digit and use only "
            "letters, digits, dot, underscore, or hyphen"
        )
    return name


def create_bottle(
    name: str,
    *,
    root: Path | None = None,
    template: Bottle | None = None,
) -> Bottle:
    """Bootstrap a new empty bottle under the library root.

    Writes imgdb.ini, data/, images/, and a sqlite catalog from schema.sql.
    When template is set, tag_categories and ratings are copied from it
    (so transfers can keep the same category colors).
    """
    name = validate_bottle_name(name)
    lib_root = (root if root is not None else library_root()).resolve()
    lib_root.mkdir(parents=True, exist_ok=True)
    base = (lib_root / name).resolve()
    if not str(base).startswith(str(lib_root)):
        raise ValueError("bottle path escapes library root")
    if is_bottle(base):
        raise FileExistsError(f"bottle already exists: {base}")
    if base.exists() and any(base.iterdir()):
        raise FileExistsError(f"directory is not empty: {base}")

    data = base / "data"
    images = base / "images"
    data.mkdir(parents=True, exist_ok=True)
    images.mkdir(parents=True, exist_ok=True)
    (base / "imgdb.ini").write_text(
        f"data={data}\nimages={images}\n", encoding="utf-8"
    )
    db_path = data / "imgdb.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(schema_sql())
        if template is not None:
            _copy_catalog_meta(template, conn)
        conn.commit()
    finally:
        conn.close()
    return Bottle(base)


def _copy_catalog_meta(template: Bottle, dest_conn: sqlite3.Connection) -> None:
    """Replace default categories/ratings with those from template."""
    dest_conn.execute("DELETE FROM tag_categories")
    dest_conn.execute("DELETE FROM ratings")
    for row in template.conn.execute(
        """
        SELECT category_id, display_singular, display_plural, orig_id, color
        FROM tag_categories ORDER BY category_id
        """
    ):
        dest_conn.execute(
            """
            INSERT INTO tag_categories(
                category_id, display_singular, display_plural, orig_id, color
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                int(row["category_id"]),
                row["display_singular"],
                row["display_plural"],
                row["orig_id"],
                row["color"],
            ),
        )
    for row in template.conn.execute(
        "SELECT rating_id, orig_code, description FROM ratings ORDER BY rating_id"
    ):
        dest_conn.execute(
            """
            INSERT INTO ratings(rating_id, orig_code, description)
            VALUES (?, ?, ?)
            """,
            (int(row["rating_id"]), row["orig_code"], row["description"]),
        )
