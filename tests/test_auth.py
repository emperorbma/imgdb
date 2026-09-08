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
