from imgdb_app.auth import login


def test_admin_empty_password_is_admin(dummy_bottle):
    user = login(dummy_bottle, "Admin", "")
    assert user is not None
    assert user.is_admin
    assert user.user_id == 1


def test_anonymous_is_not_admin(dummy_bottle):
    user = login(dummy_bottle, "Anonymous", "")
    assert user is not None
    assert not user.is_admin
    assert user.user_id == 2


def test_bad_password_fails(dummy_bottle):
    dummy_bottle.conn.execute(
        "UPDATE users SET password='secret' WHERE user_name='Admin'"
    )
    dummy_bottle.conn.commit()
    assert login(dummy_bottle, "Admin", "nope") is None
    user = login(dummy_bottle, "Admin", "SECRET")
    assert user is not None and user.is_admin


def test_unknown_user_fails(dummy_bottle):
    assert login(dummy_bottle, "no-such", "") is None


def test_show_ratings_roundtrip(dummy_bottle):
    from imgdb_app.auth import (
        list_ratings,
        parse_show_ratings,
        rating_allowed,
        save_show_ratings,
    )

    dummy_bottle.conn.executemany(
        "INSERT INTO ratings (rating_id, orig_code, description) VALUES (?, ?, ?)",
        [(1, "u", "unrated"), (4, "e", "explicit"), (5, None, "extreme")],
    )
    dummy_bottle.conn.commit()
    assert [rid for rid, _label in list_ratings(dummy_bottle)] == [1, 4, 5]
    assert parse_show_ratings("") is None
    assert parse_show_ratings(None) is None
    assert rating_allowed("", 0)
    assert rating_allowed("1;2", 0)
    assert not rating_allowed("4", 0)
    assert not rating_allowed("-", 1)
    text = save_show_ratings(dummy_bottle, 1, [4, 1])
    assert text == "1;4"
    user = login(dummy_bottle, "Admin", "")
    assert user is not None
    assert user.show_ratings == "1;4"
