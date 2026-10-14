from imgdb_app.query import list_tables, run_sql


def test_query_select_and_update(dummy_bottle):
    assert "images" in list_tables(dummy_bottle)
    selected = run_sql(dummy_bottle, "SELECT image_id FROM images ORDER BY image_id")
    assert selected.columns == ["image_id"]
    assert selected.changed is False
    assert len(selected.rows) == 2
    changed = run_sql(dummy_bottle, "UPDATE images SET rating_id=4 WHERE image_id > 0")
    assert changed.changed is True
    assert changed.rowcount == 2
    again = run_sql(dummy_bottle, "SELECT rating_id FROM images")
    assert {row[0] for row in again.rows} == {4}


def test_query_rejects_two_statements(dummy_bottle):
    try:
        run_sql(dummy_bottle, "SELECT 1; SELECT 2")
    except ValueError as exc:
        assert "one statement" in str(exc)
    else:
        raise AssertionError("two statements should fail")
