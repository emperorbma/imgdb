from __future__ import annotations

from pathlib import Path

import pytest

from imgdb_app.bottle import (
    Bottle,
    create_bottle,
    is_bottle,
    load_master_settings,
    rename_bottle,
    save_master_settings,
    validate_bottle_name,
)
from imgdb_app.files import add_image, get_image
from imgdb_app.search import save_image_tags
from imgdb_app.transfer import plan_transfer, transfer_image
from PIL import Image


def test_validate_bottle_name_rejects_bad():
    with pytest.raises(ValueError):
        validate_bottle_name("")
    with pytest.raises(ValueError):
        validate_bottle_name("source")
    with pytest.raises(ValueError):
        validate_bottle_name("../escape")
    with pytest.raises(ValueError):
        validate_bottle_name(".hidden")
    assert validate_bottle_name(" Archive_1 ") == "Archive_1"
    assert validate_bottle_name("foo.bar") == "foo.bar"


def test_rename_bottle_updates_directory_and_known(tmp_path: Path):
    lib = tmp_path / "lib"
    lib.mkdir()
    cfg = tmp_path / "imgdb.master.ini"
    bottle = create_bottle("old.name", root=lib)
    bottle.close()
    save_master_settings(lib, ["old.name", "other"], cfg)
    dest = rename_bottle(
        lib / "old.name", "new_name", root=lib, config_path=cfg
    )
    assert dest == (lib / "new_name").resolve()
    assert is_bottle(dest)
    assert not (lib / "old.name").exists()
    _root, known = load_master_settings(cfg)
    assert known == ("new_name", "other")


def test_create_bottle_bootstraps_layout(tmp_path: Path):
    bottle = create_bottle("fresh", root=tmp_path)
    assert is_bottle(bottle.base)
    assert (bottle.base / "imgdb.ini").is_file()
    assert bottle.images_dir.is_dir()
    assert bottle.conn.execute("SELECT user_name FROM users WHERE user_id=1").fetchone()[
        0
    ] == "Admin"
    assert (
        bottle.conn.execute(
            "SELECT show_ratings FROM users WHERE user_name='Admin'"
        ).fetchone()[0]
        == ""
    )
    assert bottle.conn.execute("SELECT COUNT(*) FROM ratings").fetchone()[0] == 5
    bottle.close()


def test_create_bottle_refuses_existing(tmp_path: Path):
    create_bottle("once", root=tmp_path).close()
    with pytest.raises(FileExistsError):
        create_bottle("once", root=tmp_path)


def test_create_bottle_copies_categories_from_template(tmp_path: Path):
    src = create_bottle("src", root=tmp_path)
    src.conn.execute(
        """
        INSERT INTO tag_categories(category_id, display_singular, display_plural, orig_id, color)
        VALUES (2, 'Character', 'Characters', 'character', '#00ccff')
        """
    )
    src.conn.commit()
    dest = create_bottle("dst", root=tmp_path, template=src)
    rows = dest.conn.execute(
        "SELECT display_singular FROM tag_categories ORDER BY category_id"
    ).fetchall()
    assert [r[0] for r in rows] == ["Artist", "Character"]
    src.close()
    dest.close()


def test_transfer_into_new_bottle_with_generate(tmp_path: Path):
    src = create_bottle("from", root=tmp_path)
    png = tmp_path / "dot.png"
    Image.new("RGB", (4, 4), (9, 9, 9)).save(png)
    iid = add_image(src, png)
    save_image_tags(src, iid, "solo")
    dest = create_bottle("to", root=tmp_path, template=src)
    plan = plan_transfer(src, dest, iid)
    assert plan.missing == ["solo"]
    result = transfer_image(src, dest, iid, generate_tags=True)
    assert get_image(dest, result.dest_image_id) is not None
    src.close()
    dest.close()
