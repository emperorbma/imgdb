"""Open an imgdb bottle: directory + imgdb.ini + sqlite + hashed files."""

from __future__ import annotations

import os
import re
import sqlite3
from configparser import ConfigParser
from pathlib import Path

# Fallback when imgdb.master.ini is missing or has no bottles.known.
DEFAULT_KNOWN_BOTTLES = ("2d", "3d")
MASTER_CONFIG_NAME = "imgdb.master.ini"
# Pre-rename machine file; still read if no master.ini is present.
LEGACY_LOCAL_CONFIG_NAME = "imgdb.local.ini"
ENV_MASTER_CONFIG = "IMGDB_MASTER_CONFIG"
ENV_LOCAL_CONFIG = "IMGDB_LOCAL_CONFIG"  # legacy alias for ENV_MASTER_CONFIG
ENV_LIBRARY_ROOT = "IMGDB_LIBRARY_ROOT"
_SKIP_DIRS = frozenset({"source", "source.old", "In", "inst"})
_SCHEMA_PATH = Path(__file__).with_name("schema.sql")
_BOTTLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def repo_root() -> Path:
    """Git / uv project root (directory that contains imgdb_app/)."""
    return Path(__file__).resolve().parents[1]


def master_config_candidates() -> list[Path]:
    """Places we look for the library master config (first existing wins)."""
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

    for key in (ENV_MASTER_CONFIG, ENV_LOCAL_CONFIG):
        env = os.environ.get(key, "").strip()
        if env:
            _add(Path(env))
            break
    parent = repo_root().parent
    repo = repo_root()
    # Prefer beside the git tree over source/, so an accidental repo copy
    # does not hide the real library config. Master name before legacy.
    _add(parent / MASTER_CONFIG_NAME)
    _add(repo / MASTER_CONFIG_NAME)
    _add(parent / LEGACY_LOCAL_CONFIG_NAME)
    _add(repo / LEGACY_LOCAL_CONFIG_NAME)
    return found


def master_config_path() -> Path:
    """Config file to read/write: existing candidate, else beside the git tree."""
    for path in master_config_candidates():
        if path.is_file():
            return path
    return repo_root().parent / MASTER_CONFIG_NAME


def load_master_settings(path: Path | None = None) -> tuple[Path, tuple[str, ...]]:
    """Library root and prefer-listed bottle entries from imgdb.master.ini.

    Search order for the config file (unless ``path`` is passed):
    ``IMGDB_MASTER_CONFIG`` (or legacy ``IMGDB_LOCAL_CONFIG``),
    ``<repo>/../imgdb.master.ini``, ``<repo>/imgdb.master.ini``,
    then the same locations with legacy ``imgdb.local.ini``.

    ``IMGDB_LIBRARY_ROOT`` overrides ``[library] root=`` when set.

    Missing file → parent of the repo and DEFAULT_KNOWN_BOTTLES.
    Empty bottles.known → prefer-list is empty (scan-only).
    Entries are either names under the library root or absolute paths.
    """
    cfg_path = path if path is not None else master_config_path()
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


def save_master_settings(
    root: Path,
    known: tuple[str, ...] | list[str],
    path: Path | None = None,
) -> Path:
    """Write imgdb.master.ini (gitignored) with library root and known list."""
    cfg_path = path if path is not None else master_config_path()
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
            "# imgdb library master settings (gitignored). "
            "See imgdb.master.example.ini.\n\n"
        )
        cp.write(fh)
    return cfg_path


# Back-compat aliases (pre-master-ini rename).
LOCAL_CONFIG_NAME = MASTER_CONFIG_NAME
local_config_candidates = master_config_candidates
local_config_path = master_config_path
load_local_settings = load_master_settings
save_local_settings = save_master_settings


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


def resolve_bottle_dirs(base: Path) -> tuple[Path, Path, bool]:
    """Return ``(data_dir, images_dir, used_local_fallback)``.

    Honors ``imgdb.ini`` ``data=`` / ``images=`` when they point at a live
    catalog. After a library move, those paths are often still absolute under
    the old tree; if the ini target has no sqlite but ``{base}/data/imgdb.sqlite``
    exists, fall back to the directories under ``base``.
    """
    base = base.resolve()
    local_data = base / "data"
    local_images = base / "images"
    local_sqlite = local_data / "imgdb.sqlite"
    ini = base / "imgdb.ini"
    if not ini.is_file():
        return local_data, local_images, False

    data_s, images_s = _read_ini(ini)
    data = _resolve(base, data_s)
    images = _resolve(base, images_s)
    used_fallback = False
    if not (data / "imgdb.sqlite").is_file() and local_sqlite.is_file():
        data = local_data
        used_fallback = True
    if used_fallback and local_images.is_dir():
        # Data moved locally — keep images with it even if the old images= path still exists.
        images = local_images
    elif not images.is_dir() and local_images.is_dir():
        images = local_images
        used_fallback = True
    return data, images, used_fallback


def write_bottle_ini(base: Path, data: Path, images: Path) -> None:
    """Write imgdb.ini; use paths relative to base when possible."""

    def _fmt(p: Path) -> str:
        try:
            rel = p.resolve().relative_to(base.resolve())
            return rel.as_posix()
        except ValueError:
            return str(p.resolve())

    (base / "imgdb.ini").write_text(
        f"data={_fmt(data)}\nimages={_fmt(images)}\n",
        encoding="utf-8",
    )


def repair_bottle_ini(base: Path) -> bool:
    """Rewrite stale absolute data=/images= to local dirs. True if rewritten."""
    data, images, used_fallback = resolve_bottle_dirs(base)
    if not used_fallback or not (data / "imgdb.sqlite").is_file():
        return False
    write_bottle_ini(base, data, images)
    return True


def repair_bottles_under(
    root: Path | None = None,
) -> list[Path]:
    """Rewrite stale inis for every bottle under the library root. Returns paths fixed."""
    root = (root if root is not None else library_root()).resolve()
    fixed: list[Path] = []
    for path in discover_bottles(root):
        if repair_bottle_ini(path):
            fixed.append(path)
    return fixed


def add_bottle_from_path(
    path: Path,
    *,
    config_path: Path | None = None,
) -> Path:
    """Register an existing bottle directory in imgdb.master.ini and return it."""
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise NotADirectoryError(path)
    # Reorganized trees often keep absolute data= from the old location.
    repair_bottle_ini(path)
    if not is_bottle(path):
        data, _images, _fb = resolve_bottle_dirs(path)
        raise ValueError(
            f"not a bottle (need imgdb.ini + sqlite): {path} "
            f"(looked for {data / 'imgdb.sqlite'})"
        )

    cfg_path = config_path if config_path is not None else master_config_path()
    root, known = load_master_settings(cfg_path)
    entry = known_entry_for(path, root)
    resolved_known = {resolve_known_entry(k, root) for k in known}
    if path in resolved_known:
        return path

    save_master_settings(root, list(known) + [entry], cfg_path)
    return path


def sqlite_path_for(base: Path) -> Path:
    """Where imgdb.sqlite would be if `base` were a bottle (ini or data/)."""
    data, _images, _fb = resolve_bottle_dirs(base)
    return data / "imgdb.sqlite"


def is_bottle(base: Path) -> bool:
    return sqlite_path_for(base).is_file()


class Bottle:
    def __init__(self, base: Path):
        self.base = base.resolve()
        data, images, used_fallback = resolve_bottle_dirs(self.base)
        self.data_dir = data
        self.images_dir = images
        self.thumbs_dir = self.base / "thumbs"
        self.db_path = self.data_dir / "imgdb.sqlite"
        if not self.db_path.is_file():
            cfg = master_config_path()
            ini = self.base / "imgdb.ini"
            ini_note = ""
            if ini.is_file():
                data_s, images_s = _read_ini(ini)
                ini_note = f"; imgdb.ini data={data_s!r} images={images_s!r}"
            raise FileNotFoundError(
                f"no sqlite at {self.db_path} "
                f"(bottle base {self.base}; library root {library_root()}; "
                f"config {cfg}{' (missing)' if not cfg.is_file() else ''}"
                f"{ini_note})"
            )
        # Persist relative data=/images= after a library move so later tools
        # do not keep following dead absolute paths.
        if used_fallback:
            write_bottle_ini(self.base, self.data_dir, self.images_dir)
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

    From imgdb.master.ini ``[library] root=``. When unset, defaults to the
    parent of this git tree (the classic ``…/imgdb/source`` → ``…/imgdb`` layout).
    Relative ``bottles.known`` names resolve against this path.
    """
    root, _known = load_master_settings()
    return root


def set_library_root(
    path: Path,
    *,
    config_path: Path | None = None,
) -> Path:
    """Set the library base path in imgdb.master.ini; keep the known list."""
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise NotADirectoryError(path)
    cfg_path = config_path if config_path is not None else master_config_path()
    _old_root, known = load_master_settings(cfg_path)
    save_master_settings(path, known, cfg_path)
    return path


def discover_bottles(root: Path | None = None) -> list[Path]:
    lib_root, known = load_master_settings()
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


def rename_bottle(
    path: Path,
    new_name: str,
    *,
    root: Path | None = None,
    config_path: Path | None = None,
) -> Path:
    """Rename a bottle directory and update ``bottles.known`` if listed.

    The bottle must not have an open ``Bottle`` connection to ``path``.
    ``new_name`` must pass ``validate_bottle_name`` (leading dots are rejected;
    dots elsewhere are fine).
    """
    new_name = validate_bottle_name(new_name)
    old = path.expanduser().resolve()
    if not is_bottle(old):
        raise ValueError(f"not a bottle: {old}")

    lib_root = (root if root is not None else library_root()).resolve()
    try:
        old.relative_to(lib_root)
        under_lib = True
    except ValueError:
        under_lib = False
    if under_lib:
        dest = (lib_root / new_name).resolve()
        if not str(dest).startswith(str(lib_root)):
            raise ValueError("bottle path escapes library root")
    else:
        # Outside the library root: rename beside the current directory.
        dest = (old.parent / new_name).resolve()

    if dest == old:
        return old
    if dest.exists():
        raise FileExistsError(f"destination already exists: {dest}")

    old.rename(dest)
    if not is_bottle(dest):
        # Extremely unlikely; roll back the directory name if we can.
        try:
            dest.rename(old)
        except OSError:
            pass
        raise ValueError(f"rename left a non-bottle at {dest}")

    cfg_path = config_path if config_path is not None else master_config_path()
    cfg_root, known = load_master_settings(cfg_path)
    new_known: list[str] = []
    replaced = False
    for entry in known:
        primary = resolve_known_entry(entry, cfg_root)
        listed = resolve_known_bottle(entry, cfg_root)
        if primary == old or listed == old:
            new_known.append(known_entry_for(dest, cfg_root))
            replaced = True
        else:
            new_known.append(entry)
    if replaced:
        save_master_settings(cfg_root, new_known, cfg_path)
    repair_bottle_ini(dest)
    return dest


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
