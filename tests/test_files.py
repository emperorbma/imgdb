from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.files import (
    DuplicateHash,
    add_image,
    export_image,
    file_md5,
    find_hash,
    get_image,
    read_exif,
    replace_image,
)


def _png(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (4, 4), color).save(path)
    return path


def test_add_inserts_row_and_hashed_file(dummy_bottle, tmp_path: Path):
    src = _png(tmp_path / "green.png", (0, 255, 0))
    expected = file_md5(src)
    new_id = add_image(dummy_bottle, src)
    rec = get_image(dummy_bottle, new_id)
    assert rec is not None
    assert rec["hash"] == expected
    assert rec["ext"] == "png"
    assert rec["width"] == 4 and rec["height"] == 4
    dest = dummy_bottle.file_for(expected)
    assert dest.is_file()
    assert file_md5(dest) == expected
    assert find_hash(dummy_bottle, expected) == new_id


def test_add_duplicate_hash_raises_existing_id(dummy_bottle):
    stored, = dummy_bottle.conn.execute(
        "SELECT hash FROM images LIMIT 1"
    ).fetchone()
    iid = find_hash(dummy_bottle, stored)
    src = dummy_bottle.file_for(stored)
    with pytest.raises(DuplicateHash) as ei:
        add_image(dummy_bottle, src)
    assert ei.value.image_id == iid
    assert ei.value.file_hash == stored


def test_replace_rewrites_hash_and_removes_old(dummy_bottle, tmp_path: Path):
    old_id, old_hash = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images LIMIT 1"
    ).fetchone()
    old_path = dummy_bottle.file_for(old_hash)
    assert old_path.is_file()
    src = _png(tmp_path / "navy.png", (0, 0, 80))
    new_hash = replace_image(dummy_bottle, old_id, src)
    assert new_hash == file_md5(src)
    assert new_hash != old_hash
    assert not old_path.is_file()
    assert dummy_bottle.file_for(new_hash).is_file()
    rec = get_image(dummy_bottle, old_id)
    assert rec["hash"] == new_hash
    assert rec["filename"] == "navy.png"


def test_replace_rejects_hash_owned_by_other_row(dummy_bottle):
    rows = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images ORDER BY image_id"
    ).fetchall()
    a_id, _a_hash = rows[0]
    _b_id, b_hash = rows[1]
    with pytest.raises(DuplicateHash) as ei:
        replace_image(dummy_bottle, a_id, dummy_bottle.file_for(b_hash))
    assert ei.value.image_id == _b_id


def test_export_writes_copy_with_extension(dummy_bottle, tmp_path: Path):
    iid, h, ext = dummy_bottle.conn.execute(
        "SELECT image_id, hash, ext FROM images LIMIT 1"
    ).fetchone()
    dest = tmp_path / "out" / "copy"
    written = export_image(dummy_bottle, iid, dest)
    assert written.suffix == f".{ext}"
    assert written.is_file()
    assert file_md5(written) == h


def test_export_suggested_name_restores_extension():
    from imgdb_app.files import export_suggested_name, export_suggested_path

    # Catalog often stores a truncated basename with no extension.
    assert (
        export_suggested_name(
            {"image_id": 9, "filename": "very_long_photo_name_cut_off", "ext": "png"}
        )
        == "very_long_photo_name_cut_off.png"
    )
    assert (
        export_suggested_name({"image_id": 3, "filename": "shot.jpg", "ext": "jpg"})
        == "shot.jpg"
    )
    assert export_suggested_name({"image_id": 7, "filename": "", "ext": "webp"}) == (
        "image_7.webp"
    )
    path = export_suggested_path(
        {"image_id": 1, "filename": "x", "ext": "png"}, directory=Path("/tmp")
    )
    assert path == Path("/tmp/x.png")


def test_read_exif_empty_for_png_without_exif(tmp_path: Path):
    src = _png(tmp_path / "plain.png", (1, 2, 3))
    assert read_exif(src) == []


def test_read_exif_returns_jpeg_tags(tmp_path: Path):
    src = tmp_path / "cam.jpg"
    im = Image.new("RGB", (32, 24), (10, 20, 30))
    exif = im.getexif()
    exif[271] = "imgdb-test-make"  # Make
    exif[272] = "unit-cam"  # Model
    im.save(src, exif=exif)
    rows = dict(read_exif(src))
    assert rows.get("Make") == "imgdb-test-make"
    assert rows.get("Model") == "unit-cam"
