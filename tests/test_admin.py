import sqlite3

from imgdb_app.admin import (
    backup_database,
    delete_alias,
    list_aliases,
    recount_tags,
    upsert_alias,
)
from imgdb_app.search import resolve_tag_ids, save_image_tags, search_images


def test_backup_copies_sqlite(dummy_bottle, tmp_path):
    dest = tmp_path / "bak" / "imgdb.sqlite"
    written = backup_database(dummy_bottle, dest)
    assert written.is_file()
    con = sqlite3.connect(str(written))
    n = con.execute("SELECT COUNT(*) FROM images").fetchone()[0]
    con.close()
    live = dummy_bottle.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0]
    assert n == live == 2


def test_recount_and_aliases(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "canonical")
    dummy_bottle.conn.execute(
        "UPDATE tags SET count=999 WHERE tag_name='canonical'"
    )
    dummy_bottle.conn.commit()
    recount_tags(dummy_bottle)
    count = dummy_bottle.conn.execute(
        "SELECT count FROM tags WHERE tag_name='canonical'"
    ).fetchone()[0]
    assert count == 1

    tid = upsert_alias(dummy_bottle, "Canon", "canonical")
    rows = list_aliases(dummy_bottle)
    assert ("canon", tid, "canonical") in rows
    ids = resolve_tag_ids(dummy_bottle, ["canon"])
    assert ids == [tid]
    hits = search_images(dummy_bottle, "canon")
    assert any(h["image_id"] == iid for h in hits)
    delete_alias(dummy_bottle, "canon")
    assert list_aliases(dummy_bottle) == []
