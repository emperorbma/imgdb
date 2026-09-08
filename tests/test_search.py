from imgdb_app.search import save_image_tags, tags_for_image


def test_save_tags_roundtrip_on_dummy(dummy_bottle):
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "alpha beta")
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["alpha", "beta"]
    save_image_tags(dummy_bottle, iid, "beta")
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["beta"]
    count = dummy_bottle.conn.execute(
        "SELECT count FROM tags WHERE tag_name='alpha'"
    ).fetchone()[0]
    assert count == 0
