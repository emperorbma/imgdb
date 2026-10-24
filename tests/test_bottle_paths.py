from __future__ import annotations

import sqlite3
from pathlib import Path

from imgdb_app.bottle import (
    Bottle,
    add_bottle_from_path,
    is_bottle,
    repair_bottle_ini,
    resolve_bottle_dirs,
    schema_sql,
)


def _seed_sqlite(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(schema_sql())
    conn.commit()
    conn.close()


def test_is_bottle_falls_back_when_ini_data_points_at_old_tree(tmp_path: Path):
    old = tmp_path / "imgdb" / "2d"
    new = tmp_path / "imgdb-data" / "2d"
    new_data = new / "data"
    new_images = new / "images"
    new_data.mkdir(parents=True)
    new_images.mkdir()
    _seed_sqlite(new_data / "imgdb.sqlite")
    # Stale absolute paths from before the move.
    (new / "imgdb.ini").write_text(
        f"data={old / 'data'}\nimages={old / 'images'}\n",
        encoding="utf-8",
    )
    assert is_bottle(new)
    data, images, used = resolve_bottle_dirs(new)
    assert used
    assert data == new_data.resolve()
    assert images == new_images.resolve()
    bottle = Bottle(new)
    assert bottle.db_path == new_data.resolve() / "imgdb.sqlite"
    bottle.close()


def test_repair_bottle_ini_rewrites_relative_paths(tmp_path: Path):
    old = tmp_path / "imgdb" / "2d"
    new = tmp_path / "imgdb-data" / "2d"
    (new / "data").mkdir(parents=True)
    (new / "images").mkdir()
    _seed_sqlite(new / "data" / "imgdb.sqlite")
    (new / "imgdb.ini").write_text(
        f"data={old / 'data'}\nimages={old / 'images'}\n",
        encoding="utf-8",
    )
    assert repair_bottle_ini(new)
    text = (new / "imgdb.ini").read_text(encoding="utf-8")
    assert "data=data" in text
    assert "images=images" in text
    assert str(old) not in text


def test_add_bottle_from_path_repairs_stale_ini(tmp_path: Path):
    lib = tmp_path / "imgdb-data"
    old = tmp_path / "imgdb" / "2d"
    bottle_dir = lib / "2d"
    (bottle_dir / "data").mkdir(parents=True)
    (bottle_dir / "images").mkdir()
    _seed_sqlite(bottle_dir / "data" / "imgdb.sqlite")
    (bottle_dir / "imgdb.ini").write_text(
        f"data={old / 'data'}\nimages={old / 'images'}\n",
        encoding="utf-8",
    )
    cfg = tmp_path / "imgdb.master.ini"
    cfg.write_text(
        f"[library]\nroot = {lib}\n[bottles]\nknown =\n",
        encoding="utf-8",
    )
    added = add_bottle_from_path(bottle_dir, config_path=cfg)
    assert added == bottle_dir.resolve()
    assert "data=data" in (bottle_dir / "imgdb.ini").read_text(encoding="utf-8")


def test_open_bottle_rewrites_stale_ini(tmp_path: Path):
    old = tmp_path / "imgdb" / "2d"
    new = tmp_path / "imgdb-data" / "2d"
    (new / "data").mkdir(parents=True)
    (new / "images").mkdir()
    _seed_sqlite(new / "data" / "imgdb.sqlite")
    (new / "imgdb.ini").write_text(
        f"data={old / 'data'}\nimages={old / 'images'}\n",
        encoding="utf-8",
    )
    bottle = Bottle(new)
    bottle.close()
    text = (new / "imgdb.ini").read_text(encoding="utf-8")
    assert "data=data" in text
    assert str(old) not in text
