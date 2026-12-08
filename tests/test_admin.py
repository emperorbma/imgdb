import sqlite3

from imgdb_app.admin import (
    add_rating,
    add_tag_category,
    backup_database,
    create_user,
    delete_alias,
    delete_rating,
    delete_tag,
    delete_tag_category,
    list_aliases,
    list_ratings_detail,
    list_tag_categories,
    list_tags,
    list_user_classes,
    list_users,
    parse_tag_count_filter,
    recount_tags,
    rename_tag,
    update_rating,
    update_tag,
    update_tag_category,
    update_user,
    upsert_alias,
)
from imgdb_app.auth import login
from imgdb_app.search import resolve_tag_ids, save_image_tags, search_images, tags_for_image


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


def test_rename_tag_simple(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "oldname")
    result = rename_tag(dummy_bottle, "oldname", "newname")
    assert result["merged"] is False
    assert result["new_name"] == "newname"
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["newname"]
    assert (
        dummy_bottle.conn.execute(
            "SELECT COUNT(*) FROM tags WHERE tag_name='oldname'"
        ).fetchone()[0]
        == 0
    )


def test_rename_tag_merges_into_existing(dummy_bottle):
    rows = dummy_bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id"
    ).fetchall()
    a_id, b_id = int(rows[0][0]), int(rows[1][0])
    save_image_tags(dummy_bottle, a_id, "alpha")
    save_image_tags(dummy_bottle, b_id, "beta")
    result = rename_tag(dummy_bottle, "beta", "alpha")
    assert result["merged"] is True
    assert [t[3] for t in tags_for_image(dummy_bottle, b_id)] == ["alpha"]
    assert (
        dummy_bottle.conn.execute(
            "SELECT COUNT(*) FROM tags WHERE tag_name='beta'"
        ).fetchone()[0]
        == 0
    )
    count = dummy_bottle.conn.execute(
        "SELECT count FROM tags WHERE tag_name='alpha'"
    ).fetchone()[0]
    assert count == 2


def test_rename_tag_into_alias_target(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "canonical other")
    upsert_alias(dummy_bottle, "nick", "canonical")
    other_id = dummy_bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id DESC LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, other_id, "other")
    result = rename_tag(dummy_bottle, "other", "nick")
    assert result["merged"] is True
    names = [t[3] for t in tags_for_image(dummy_bottle, other_id)]
    assert names == ["canonical"]


def test_parse_tag_count_filter_blank_and_zero():
    assert parse_tag_count_filter("") is None
    assert parse_tag_count_filter("  ") is None
    assert parse_tag_count_filter("0") == 0
    assert parse_tag_count_filter(" 12 ") == 12
    for bad in ("zero", "1.5", "1_0"):
        try:
            parse_tag_count_filter(bad)
        except ValueError as exc:
            assert "whole number" in str(exc)
        else:
            raise AssertionError(f"expected ValueError for {bad!r}")


def test_list_tags_filters_by_exact_count_including_zero(dummy_bottle):
    """Count 0 is a real filter. It does not drop the tag, category, or alias."""
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "used_tag")
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('unused_kept', 0, 1, 1)"
    )
    dummy_bottle.conn.commit()
    upsert_alias(dummy_bottle, "old_name", "unused_kept")

    zeros = list_tags(dummy_bottle, count=0)
    assert [r["tag_name"] for r in zeros] == ["unused_kept"]
    assert zeros[0]["count"] == 0
    assert zeros[0]["category_id"] == 1
    assert zeros[0]["aliases"] == ["old_name"]

    ones = list_tags(dummy_bottle, count=1)
    assert [r["tag_name"] for r in ones] == ["used_tag"]
    assert "unused_kept" not in [r["tag_name"] for r in ones]

    by_alias = list_tags(dummy_bottle, "old_name", count=0)
    assert [r["tag_name"] for r in by_alias] == ["unused_kept"]
    assert list_tags(dummy_bottle, "old_name", count=1) == []
    assert list_tags(dummy_bottle, "used_tag", count=0) == []

    kept = dummy_bottle.conn.execute(
        "SELECT count, category_id FROM tags WHERE tag_name='unused_kept'"
    ).fetchone()
    assert tuple(kept) == (0, 1)
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tag_aliases WHERE alias='old_name'"
        ).fetchone()
        is not None
    )


def test_list_tags_includes_aliases_and_filter(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "fox_girl")
    upsert_alias(dummy_bottle, "kitsune", "fox_girl")
    rows = list_tags(dummy_bottle)
    fox = next(r for r in rows if r["tag_name"] == "fox_girl")
    assert fox["aliases"] == ["kitsune"]
    assert fox["category_id"] == 0
    assert fox["category_name"] == ""
    filtered = list_tags(dummy_bottle, "kitsune")
    assert [r["tag_name"] for r in filtered] == ["fox_girl"]


def test_update_tag_sets_category(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "solo")
    cats = list_tag_categories(dummy_bottle)
    assert cats
    dummy_bottle.conn.execute(
        """
        INSERT INTO tag_categories(
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (2, 'Character', 'Characters', 'character', '#00ccff')
        """
    )
    dummy_bottle.conn.commit()
    tid = dummy_bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name='solo'"
    ).fetchone()[0]
    result = update_tag(dummy_bottle, tid, category_id=2)
    assert result["category_id"] == 2
    row = next(r for r in list_tags(dummy_bottle) if r["tag_id"] == tid)
    assert row["category_name"] == "Character"
    cleared = update_tag(dummy_bottle, tid, category_id=0)
    assert cleared["category_id"] == 0
    row = next(r for r in list_tags(dummy_bottle) if r["tag_id"] == tid)
    assert row["category_id"] == 0
    assert row["category_name"] == ""


def test_delete_tag_removes_row_aliases_and_links(dummy_bottle):
    rows = dummy_bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id"
    ).fetchall()
    a_id, b_id = int(rows[0][0]), int(rows[1][0])
    save_image_tags(dummy_bottle, a_id, "dropme keep")
    save_image_tags(dummy_bottle, b_id, "dropme")
    upsert_alias(dummy_bottle, "nick", "dropme")
    tid = int(
        dummy_bottle.conn.execute(
            "SELECT tag_id FROM tags WHERE tag_name='dropme'"
        ).fetchone()[0]
    )
    result = delete_tag(dummy_bottle, tid)
    assert result["tag_id"] == tid
    assert result["tag_name"] == "dropme"
    assert result["aliases_removed"] == 1
    assert result["links_removed"] == 2
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tags WHERE tag_id=?", (tid,)
        ).fetchone()
        is None
    )
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tag_aliases WHERE alias='nick' OR tag_id=?",
            (tid,),
        ).fetchone()
        is None
    )
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM image_tags WHERE tag_id=?", (tid,)
        ).fetchone()
        is None
    )
    assert [t[3] for t in tags_for_image(dummy_bottle, a_id)] == ["keep"]
    assert tags_for_image(dummy_bottle, b_id) == []
    assert (
        dummy_bottle.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        == 2
    )
    try:
        delete_tag(dummy_bottle, tid)
        raise AssertionError("missing tag should fail")
    except ValueError as exc:
        assert "not found" in str(exc)


def test_ratings_editor_update_add_delete(dummy_bottle):
    rows = list_ratings_detail(dummy_bottle)
    assert any(r["rating_id"] == 2 and r["description"] == "safe" for r in rows)
    updated = update_rating(dummy_bottle, 2, description="Safe", orig_code="S")
    assert updated["description"] == "Safe"
    assert updated["orig_code"] == "S"
    added = add_rating(dummy_bottle, description="custom", orig_code="c")
    assert added["rating_id"] >= 6
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=? WHERE image_id=?",
        (added["rating_id"], iid),
    )
    dummy_bottle.conn.commit()
    deleted = delete_rating(dummy_bottle, added["rating_id"], reassign_to=1)
    assert deleted["images_moved"] == 1
    assert (
        dummy_bottle.conn.execute(
            "SELECT rating_id FROM images WHERE image_id=?", (iid,)
        ).fetchone()[0]
        == 1
    )
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM ratings WHERE rating_id=?", (added["rating_id"],)
        ).fetchone()
        is None
    )


def test_category_editor_update_add_delete(dummy_bottle):
    cats = list_tag_categories(dummy_bottle)
    assert any(c["category_id"] == 1 for c in cats)
    updated = update_tag_category(
        dummy_bottle, 1, singular="Artist", plural="Artists", color="#ffcc00"
    )
    assert updated["color"] == "#ffcc00"
    added = add_tag_category(
        dummy_bottle,
        singular="Character",
        plural="Characters",
        orig_id="character",
        color="#00ccff",
    )
    assert added["category_id"] >= 2
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "hero")
    tid = dummy_bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name='hero'"
    ).fetchone()[0]
    update_tag(dummy_bottle, tid, category_id=added["category_id"])
    deleted = delete_tag_category(dummy_bottle, added["category_id"])
    assert deleted["tags_cleared"] == 1
    row = next(r for r in list_tags(dummy_bottle) if r["tag_id"] == tid)
    assert row["category_id"] == 0
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tag_categories WHERE category_id=?",
            (added["category_id"],),
        ).fetchone()
        is None
    )


def test_users_editor_create_and_update(dummy_bottle):
    classes = list_user_classes(dummy_bottle)
    assert {c["name"] for c in classes} >= {"admin", "anonymous", "user"}
    created = create_user(
        dummy_bottle,
        "Editor",
        password="secret",
        user_class_id=3,
        show_ratings="1;2",
    )
    assert created["user_id"] > 2
    users = list_users(dummy_bottle)
    assert any(u["user_name"] == "Editor" for u in users)
    updated = update_user(
        dummy_bottle,
        created["user_id"],
        name="Editor2",
        password="secret2",
        user_class_id=1,
        show_ratings="",
    )
    assert updated["user_name"] == "Editor2"
    assert updated["user_class_id"] == 1
    assert updated["show_ratings"] == ""
    user = login(dummy_bottle, "Editor2", "secret2")
    assert user is not None
    assert user.is_admin is True
    assert user.show_ratings == ""
