from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.bottle import Bottle, schema_sql
from imgdb_app.files import DuplicateHash, add_image, file_md5, get_image
from imgdb_app.search import save_image_tags
from imgdb_app.transfer import MissingTags, delete_image, plan_transfer, transfer_image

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


def _sqlite_sequence(bottle: Bottle) -> list[tuple]:
    try:
        return bottle.conn.execute(
            "SELECT name, seq FROM sqlite_sequence ORDER BY name"
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def _tag_counts(bottle: Bottle) -> dict[str, int]:
    return {
        str(name): int(count)
        for name, count in bottle.conn.execute(
            "SELECT tag_name, count FROM tags"
        )
    }


def test_delete_image_keeps_gap_tags_and_other_files(tmp_path: Path):
    """Drop one image's file, row, and links. Leave tags, ids, and neighbors."""
    bottle = _empty_bottle(tmp_path / "bot")
    a = add_image(bottle, _solid_png(tmp_path / "a.png", (1, 0, 0)))
    b = add_image(bottle, _solid_png(tmp_path / "b.png", (0, 1, 0)))
    c = add_image(bottle, _solid_png(tmp_path / "c.png", (0, 0, 1)))
    save_image_tags(bottle, a, "only_a shared")
    save_image_tags(bottle, b, "shared only_b")
    save_image_tags(bottle, c, "only_c")
    bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('unused', 0, 1, 0)"
    )
    only_b_id = int(
        bottle.conn.execute(
            "SELECT tag_id FROM tags WHERE tag_name='only_b'"
        ).fetchone()[0]
    )
    bottle.conn.execute(
        "INSERT INTO tag_aliases (alias, tag_id) VALUES ('aka_only_b', ?)",
        (only_b_id,),
    )
    bottle.conn.commit()

    recs = {
        iid: get_image(bottle, iid) for iid in (a, b, c)
    }
    paths = {iid: bottle.file_for(recs[iid]["hash"]) for iid in (a, b, c)}
    thumb_b = bottle.thumb_for(recs[b]["hash"])
    thumb_a = bottle.thumb_for(recs[a]["hash"])
    thumb_b.parent.mkdir(parents=True, exist_ok=True)
    thumb_a.parent.mkdir(parents=True, exist_ok=True)
    thumb_b.write_bytes(b"gone")
    thumb_a.write_bytes(b"stay")
    seq_before = _sqlite_sequence(bottle)
    neighbors = bottle.conn.execute(
        "SELECT image_id, hash, filename FROM images WHERE image_id!=? "
        "ORDER BY image_id",
        (b,),
    ).fetchall()
    links_before = {
        iid: [
            row[0]
            for row in bottle.conn.execute(
                """
                SELECT t.tag_name FROM image_tags it
                JOIN tags t ON t.tag_id = it.tag_id
                WHERE it.image_id=?
                ORDER BY t.tag_name
                """,
                (iid,),
            )
        ]
        for iid in (a, c)
    }

    delete_image(bottle, b)

    assert get_image(bottle, b) is None
    assert not paths[b].exists()
    assert not thumb_b.exists()
    assert paths[a].is_file() and paths[c].is_file()
    assert thumb_a.is_file() and thumb_a.read_bytes() == b"stay"
    remaining = bottle.conn.execute(
        "SELECT image_id, hash, filename FROM images ORDER BY image_id"
    ).fetchall()
    assert [tuple(row) for row in remaining] == [tuple(row) for row in neighbors]
    assert [row[0] for row in remaining] == [a, c]
    assert b not in [row[0] for row in remaining]
    assert (
        bottle.conn.execute(
            "SELECT 1 FROM image_tags WHERE image_id=?", (b,)
        ).fetchone()
        is None
    )
    for iid in (a, c):
        names = [
            row[0]
            for row in bottle.conn.execute(
                """
                SELECT t.tag_name FROM image_tags it
                JOIN tags t ON t.tag_id = it.tag_id
                WHERE it.image_id=?
                ORDER BY t.tag_name
                """,
                (iid,),
            )
        ]
        assert names == links_before[iid]
    counts = _tag_counts(bottle)
    assert counts["only_a"] == 1
    assert counts["shared"] == 1
    assert counts["only_b"] == 0
    assert counts["only_c"] == 1
    assert counts["unused"] == 0
    assert (
        bottle.conn.execute(
            "SELECT tag_id FROM tag_aliases WHERE alias='aka_only_b'"
        ).fetchone()[0]
        == only_b_id
    )
    assert _sqlite_sequence(bottle) == seq_before
    assert (bottle.base / "imgdb.ini").is_file()
    assert bottle.base.is_dir()

    nxt = add_image(bottle, _solid_png(tmp_path / "d.png", (2, 2, 2)))
    assert nxt == max(a, c) + 1
    assert nxt != b
    assert get_image(bottle, b) is None
    ids = [
        row[0]
        for row in bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    assert ids == [a, c, nxt]
    bottle.close()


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
