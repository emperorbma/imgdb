from imgdb_app.nav import (
    PAGE_SIZE,
    clamp_page,
    first_image_id,
    last_image_id,
    next_image_id,
    page_count,
    page_slice,
    prev_image_id,
)


def test_page_math():
    assert PAGE_SIZE == 10
    assert page_count(0) == 0
    assert page_count(1) == 1
    assert page_count(10) == 1
    assert page_count(11) == 2
    assert page_count(26) == 3
    assert page_count(26, 20) == 2
    assert clamp_page(0, 25) == 1
    assert clamp_page(99, 25) == 3
    assert clamp_page(99, 25, 20) == 2
    items = list(range(25))
    assert page_slice(items, 1) == list(range(10))
    assert page_slice(items, 3) == list(range(20, 25))
    assert page_slice(items, 2, 20) == list(range(20, 25))


def test_image_id_neighbors(dummy_bottle):
    ids = [
        int(r[0])
        for r in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    assert len(ids) == 2
    assert first_image_id(dummy_bottle) == ids[0]
    assert last_image_id(dummy_bottle) == ids[1]
    assert next_image_id(dummy_bottle, ids[0]) == ids[1]
    assert next_image_id(dummy_bottle, ids[1]) is None
    assert prev_image_id(dummy_bottle, ids[1]) == ids[0]
    assert prev_image_id(dummy_bottle, ids[0]) is None


def test_neighbors_skip_hidden_ratings(dummy_bottle):
    ids = [
        int(row[0])
        for row in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    dummy_bottle.conn.execute(
        "UPDATE images SET rating_id=5 WHERE image_id=?", (ids[0],)
    )
    dummy_bottle.conn.commit()
    assert first_image_id(dummy_bottle, "1") == ids[1]
    assert last_image_id(dummy_bottle, "1") == ids[1]
    assert next_image_id(dummy_bottle, ids[0], "1") == ids[1]
    assert prev_image_id(dummy_bottle, ids[1], "1") is None
