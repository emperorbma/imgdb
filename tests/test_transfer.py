from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.bottle import Bottle, schema_sql
from imgdb_app.files import DuplicateHash, add_image, file_md5, get_image
from imgdb_app.search import save_image_tags
from imgdb_app.transfer import MissingTags, plan_transfer, transfer_image

SCHEMA = schema_sql()


def _solid_png(path: Path, color: tuple[int, int, int], size: int = 8) -> Path:
    Image.new("RGB", (size, size), color).save(path)
    return path


def _empty_bottle(base: Path) -> Bottle:
    data = base / "data"
    images = base / "images"
    data.mkdir(parents=True)
    images.mkdir()
    (base / "imgdb.ini").write_text(f"data={data}\nimages={images}\n")
    conn = sqlite3.connect(str(data / "imgdb.sqlite"))
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    return Bottle(base)


@pytest.fixture
def two_bottles(tmp_path: Path) -> tuple[Bottle, Bottle, int]:
    src = _empty_bottle(tmp_path / "src")
    dest = _empty_bottle(tmp_path / "dest")
    png = _solid_png(tmp_path / "xfer.png", (10, 20, 30))
    iid = add_image(src, png)
    save_image_tags(src, iid, "alpha beta")
    return src, dest, iid


def test_plan_reports_missing_tags(two_bottles):
    src, dest, iid = two_bottles
    plan = plan_transfer(src, dest, iid)
    assert set(plan.missing) == {"alpha", "beta"}
    assert plan.dest_duplicate_id is None


def test_transfer_refuses_missing_tags(two_bottles):
    src, dest, iid = two_bottles
    with pytest.raises(MissingTags) as ei:
        transfer_image(src, dest, iid)
    assert set(ei.value.names) == {"alpha", "beta"}
    assert dest.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 0


def test_transfer_with_generate_tags_creates_and_copies(two_bottles):
    src, dest, iid = two_bottles
    rec = get_image(src, iid)
    result = transfer_image(src, dest, iid, generate_tags=True)
    assert result.dest_image_id > 0
    assert set(result.created_tags) == {"alpha", "beta"}
    assert not result.deleted_source
    dest_rec = get_image(dest, result.dest_image_id)
    assert dest_rec is not None
    assert dest_rec["hash"] == rec["hash"]
    assert dest.file_for(rec["hash"]).is_file()
    assert src.file_for(rec["hash"]).is_file()
    names = {
        r[0]
        for r in dest.conn.execute(
            """
            SELECT t.tag_name FROM image_tags it
            JOIN tags t ON t.tag_id = it.tag_id
            WHERE it.image_id=?
            """,
            (result.dest_image_id,),
        )
    }
    assert names == {"alpha", "beta"}


def test_transfer_when_dest_already_has_tags(two_bottles, tmp_path: Path):
    src, dest, iid = two_bottles
    other = add_image(dest, _solid_png(tmp_path / "seed.png", (1, 2, 3)))
    save_image_tags(dest, other, "alpha beta")
    result = transfer_image(src, dest, iid, generate_tags=False)
    assert result.created_tags == []
    names = {
        r[0]
        for r in dest.conn.execute(
            """
            SELECT t.tag_name FROM image_tags it
            JOIN tags t ON t.tag_id = it.tag_id
            WHERE it.image_id=?
            """,
            (result.dest_image_id,),
        )
    }
    assert names == {"alpha", "beta"}


def test_transfer_delete_source(two_bottles):
    src, dest, iid = two_bottles
    rec = get_image(src, iid)
    src_path = src.file_for(rec["hash"])
    assert src_path.is_file()
    result = transfer_image(
        src, dest, iid, generate_tags=True, delete_source=True
    )
    assert result.deleted_source
    assert get_image(src, iid) is None
    assert not src_path.is_file()
    assert dest.file_for(rec["hash"]).is_file()
    assert get_image(dest, result.dest_image_id) is not None


def test_transfer_duplicate_hash_on_dest(two_bottles, tmp_path: Path):
    src, dest, iid = two_bottles
    rec = get_image(src, iid)
    # Put same bytes into dest under another add path
    copy = tmp_path / "same.png"
    copy.write_bytes(src.file_for(rec["hash"]).read_bytes())
    existing = add_image(dest, copy)
    with pytest.raises(DuplicateHash) as ei:
        transfer_image(src, dest, iid, generate_tags=True)
    assert ei.value.image_id == existing
    assert ei.value.file_hash == file_md5(copy)


def test_transfer_resolves_dest_alias(two_bottles):
    src, dest, iid = two_bottles
    # Dest has canonical "alpha" under a different path via alias "α"
    dest.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) VALUES ('alpha', 0, 1, 1)"
    )
    dest.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) VALUES ('beta', 0, 1, 1)"
    )
    dest.conn.commit()
    plan = plan_transfer(src, dest, iid)
    assert plan.missing == []
    result = transfer_image(src, dest, iid)
    assert result.created_tags == []


def _set_tag_category(
    bottle: Bottle,
    tag_name: str,
    *,
    singular: str,
    plural: str,
    orig_id: str,
    color: str,
) -> int:
    next_id = int(
        bottle.conn.execute(
            "SELECT COALESCE(MAX(category_id), 0) + 1 FROM tag_categories"
        ).fetchone()[0]
    )
    bottle.conn.execute(
        """
        INSERT INTO tag_categories (
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (next_id, singular, plural, orig_id, color),
    )
    bottle.conn.execute(
        "UPDATE tags SET category_id=? WHERE tag_name=?",
        (next_id, tag_name),
    )
    bottle.conn.commit()
    return next_id


def test_transfer_creates_missing_category_with_tag(two_bottles):
    src, dest, iid = two_bottles
    src_cid = _set_tag_category(
        src,
        "alpha",
        singular="Character",
        plural="Characters",
        orig_id="character",
        color="#00ccff",
    )
    assert src_cid > 1
    result = transfer_image(src, dest, iid, generate_tags=True)
    assert "Character" in result.created_categories
    dest_cat = dest.conn.execute(
        """
        SELECT category_id, display_singular, display_plural, orig_id, color
        FROM tag_categories WHERE lower(display_singular)='character'
        """
    ).fetchone()
    assert dest_cat is not None
    assert dest_cat["display_plural"] == "Characters"
    assert dest_cat["orig_id"] == "character"
    assert dest_cat["color"] == "#00ccff"
    row = dest.conn.execute(
        "SELECT category_id FROM tags WHERE tag_name='alpha'"
    ).fetchone()
    assert int(row[0]) == int(dest_cat["category_id"])
    # Uncategorized beta stays at 0.
    beta = dest.conn.execute(
        "SELECT category_id FROM tags WHERE tag_name='beta'"
    ).fetchone()
    assert int(beta[0]) == 0


def test_transfer_reuses_existing_dest_category_by_name(two_bottles):
    src, dest, iid = two_bottles
    _set_tag_category(
        src,
        "alpha",
        singular="Character",
        plural="Characters",
        orig_id="character",
        color="#00ccff",
    )
    dest_cid = int(
        dest.conn.execute(
            "SELECT COALESCE(MAX(category_id), 0) + 1 FROM tag_categories"
        ).fetchone()[0]
    )
    dest.conn.execute(
        """
        INSERT INTO tag_categories (
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (?, 'Character', 'Characters', 'character', '#ff0000')
        """,
        (dest_cid,),
    )
    dest.conn.commit()
    result = transfer_image(src, dest, iid, generate_tags=True)
    assert result.created_categories == []
    row = dest.conn.execute(
        "SELECT category_id FROM tags WHERE tag_name='alpha'"
    ).fetchone()
    assert int(row[0]) == dest_cid
    # Existing dest color is left alone.
    color = dest.conn.execute(
        "SELECT color FROM tag_categories WHERE category_id=?", (dest_cid,)
    ).fetchone()[0]
    assert color == "#ff0000"


def test_transfer_matches_category_by_orig_id(two_bottles):
    src, dest, iid = two_bottles
    _set_tag_category(
        src,
        "alpha",
        singular="Character",
        plural="Characters",
        orig_id="character",
        color="#00ccff",
    )
    dest_cid = int(
        dest.conn.execute(
            "SELECT COALESCE(MAX(category_id), 0) + 1 FROM tag_categories"
        ).fetchone()[0]
    )
    dest.conn.execute(
        """
        INSERT INTO tag_categories (
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (?, 'Char', 'Chars', 'character', '#112233')
        """,
        (dest_cid,),
    )
    dest.conn.commit()
    result = transfer_image(src, dest, iid, generate_tags=True)
    assert result.created_categories == []
    row = dest.conn.execute(
        "SELECT category_id FROM tags WHERE tag_name='alpha'"
    ).fetchone()
    assert int(row[0]) == dest_cid


def test_transfer_does_not_recategorize_existing_dest_tag(two_bottles, tmp_path):
    src, dest, iid = two_bottles
    _set_tag_category(
        src,
        "alpha",
        singular="Character",
        plural="Characters",
        orig_id="character",
        color="#00ccff",
    )
    other = add_image(dest, _solid_png(tmp_path / "seed2.png", (9, 9, 9)))
    save_image_tags(dest, other, "alpha beta")
    # Dest alpha stays uncategorized even though source alpha is Character.
    before = int(
        dest.conn.execute(
            "SELECT category_id FROM tags WHERE tag_name='alpha'"
        ).fetchone()[0]
    )
    assert before == 0
    result = transfer_image(src, dest, iid, generate_tags=False)
    assert result.created_tags == []
    assert result.created_categories == []
    after = int(
        dest.conn.execute(
            "SELECT category_id FROM tags WHERE tag_name='alpha'"
        ).fetchone()[0]
    )
    assert after == 0
