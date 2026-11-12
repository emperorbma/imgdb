from imgdb_app.search import (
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
