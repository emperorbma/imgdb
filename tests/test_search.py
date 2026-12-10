from imgdb_app.search import (
    SEARCH_HELP,
    existing_tag_colors,
    parse_range_sql,
    remove_tag_from_image,
    save_image_tags,
    search_images,
    tags_for_image,
)


def test_save_tags_roundtrip_on_dummy(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "alpha beta")
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["alpha", "beta"]
    cats = {
        row[0]: row[1]
        for row in dummy_bottle.conn.execute(
            "SELECT tag_name, category_id FROM tags WHERE tag_name IN ('alpha','beta')"
        )
    }
    assert cats == {"alpha": 0, "beta": 0}
    save_image_tags(dummy_bottle, iid, "beta")
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["beta"]
    count = dummy_bottle.conn.execute(
        "SELECT count FROM tags WHERE tag_name='alpha'"
    ).fetchone()[0]
    assert count == 0


def test_remove_tag_from_image(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "keep drop")
    names = remove_tag_from_image(dummy_bottle, iid, "drop")
    assert names == ["keep"]


def test_search_hides_ratings_outside_the_list(dummy_bottle):
    ids = [
        int(row[0])
        for row in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=4 WHERE image_id=?", (ids[0],)
    )
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=0 WHERE image_id=?", (ids[1],)
    )
    dummy_bottle.conn.commit()
    visible = search_images(dummy_bottle, "", show_ratings="1")
    assert [row["image_id"] for row in visible] == [ids[1]]
    both = search_images(dummy_bottle, "", show_ratings="")
    assert {row["image_id"] for row in both} == set(ids)


def test_search_help_text_mentions_core_ops():
    for needle in ("-tag", "~tag", "tag*", "rating:", "order:", "mpixels"):
        assert needle in SEARCH_HELP


def test_parse_range_sql_variants():
    assert parse_range_sql("c", "100") == ("c = ?", [100])
    assert parse_range_sql("c", ">=10") == ("c >= ?", [10])
    assert parse_range_sql("c", "<=10") == ("c <= ?", [10])
    assert parse_range_sql("c", ">10") == ("c > ?", [10])
    assert parse_range_sql("c", "<10") == ("c < ?", [10])
    assert parse_range_sql("c", "10..20") == ("c BETWEEN ? AND ?", [10, 20])
    assert parse_range_sql("c", "10..") == ("c >= ?", [10])
    assert parse_range_sql("c", "..20") == ("c <= ?", [20])
    assert parse_range_sql("c", "2.5") == ("c = ?", [2.5])
    assert parse_range_sql("c", "nope") is None


def test_search_and_or_not_and_wildcard(dummy_bottle):
    a, b = [
        int(row[0])
        for row in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    save_image_tags(dummy_bottle, a, "fox_girl solo")
    save_image_tags(dummy_bottle, b, "fox_boy solo")

    both = search_images(dummy_bottle, "solo")
    assert {r["image_id"] for r in both} == {a, b}

    and_hits = search_images(dummy_bottle, "fox_girl solo")
    assert [r["image_id"] for r in and_hits] == [a]

    not_hits = search_images(dummy_bottle, "solo -fox_girl")
    assert [r["image_id"] for r in not_hits] == [b]

    or_hits = search_images(dummy_bottle, "~fox_girl ~fox_boy")
    assert {r["image_id"] for r in or_hits} == {a, b}

    wild = search_images(dummy_bottle, "fox_*")
    assert {r["image_id"] for r in wild} == {a, b}

    wild_not = search_images(dummy_bottle, "solo -fox_g*")
    assert [r["image_id"] for r in wild_not] == [b]

    missing = search_images(dummy_bottle, "no_such_tag")
    assert missing == []


def test_search_meta_id_ext_rating_order(dummy_bottle):
    ids = [
        int(row[0])
        for row in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    lo, hi = ids[0], ids[1]
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=2, width=1920, height=1080 WHERE image_id=?",
        (lo,),
    )
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=4, width=800, height=1200, "
        "source='https://example.com/x', parent_id=? WHERE image_id=?",
        (lo, hi),
    )
    dummy_bottle.conn.commit()

    by_id = search_images(dummy_bottle, f"id:{lo}")
    assert [r["image_id"] for r in by_id] == [lo]

    ranged = search_images(dummy_bottle, f"id:{lo}..{hi}")
    assert {r["image_id"] for r in ranged} == {lo, hi}

    png = search_images(dummy_bottle, "ext:png")
    assert {r["image_id"] for r in png} == {lo, hi}

    safe = search_images(dummy_bottle, "rating:safe")
    assert [r["image_id"] for r in safe] == [lo]
    not_safe = search_images(dummy_bottle, "-rating:s")
    assert [r["image_id"] for r in not_safe] == [hi]

    wide = search_images(dummy_bottle, "width:1900..")
    assert [r["image_id"] for r in wide] == [lo]

    ratio = search_images(dummy_bottle, "ratio:16:9")
    assert [r["image_id"] for r in ratio] == [lo]

    mpix = search_images(dummy_bottle, "mpixels:1..")
    assert [r["image_id"] for r in mpix] == [lo]

    src = search_images(dummy_bottle, "source:https://example")
    assert [r["image_id"] for r in src] == [hi]

    parent_none = search_images(dummy_bottle, "parent:none")
    assert [r["image_id"] for r in parent_none] == [lo]

    parented = search_images(dummy_bottle, f"parent:{lo}")
    assert {r["image_id"] for r in parented} == {lo, hi}

    asc = search_images(dummy_bottle, "order:id")
    assert [r["image_id"] for r in asc] == [lo, hi]
    desc = search_images(dummy_bottle, "order:id_desc")
    assert [r["image_id"] for r in desc] == [hi, lo]
    landscape = search_images(dummy_bottle, "order:landscape")
    assert [r["image_id"] for r in landscape] == [lo, hi]


def test_existing_tag_colors_category_alias_and_plain(dummy_bottle):
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('solo', 0, 1, 1)"
    )
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('plain', 0, 1, 0)"
    )
    dummy_bottle.conn.execute(
        """
        INSERT INTO tag_categories(
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (8, 'Blank', 'Blanks', 'blank', '')
        """
    )
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('nocolor', 0, 1, 8)"
    )
    solo_id = dummy_bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name='solo'"
    ).fetchone()[0]
    dummy_bottle.conn.execute(
        "INSERT INTO tag_aliases(alias, tag_id) VALUES ('onegirl', ?)",
        (solo_id,),
    )
    # Same spelling as a real tag: the tag's own color wins.
    dummy_bottle.conn.execute(
        "INSERT INTO tag_aliases(alias, tag_id) VALUES ('plain', ?)",
        (solo_id,),
    )
    dummy_bottle.conn.commit()
    colors = existing_tag_colors(dummy_bottle)
    assert colors["solo"] == "#cccc00"
    assert colors["onegirl"] == "#cccc00"
    assert colors["plain"] == "#888888"
    assert colors["nocolor"] == "#888888"
    assert "missing" not in colors
