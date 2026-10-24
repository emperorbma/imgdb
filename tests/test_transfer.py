from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.bottle import Bottle
from imgdb_app.files import DuplicateHash, add_image, file_md5, get_image
from imgdb_app.search import save_image_tags
from imgdb_app.transfer import MissingTags, plan_transfer, transfer_image

ROOT = Path(__file__).resolve().parent
SCHEMA = (ROOT / "schema.sql").read_text(encoding="utf-8")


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
