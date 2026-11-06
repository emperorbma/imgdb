from imgdb_app.query import default_select_sql, list_tables, quote_ident, run_sql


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


def test_default_select_sql_quotes_and_limits():
    assert default_select_sql("images") == 'SELECT * FROM "images" LIMIT 100'
    assert default_select_sql("tag_aliases", limit=20) == (
        'SELECT * FROM "tag_aliases" LIMIT 20'
    )
    assert quote_ident('weird"name') == '"weird""name"'


def test_query_dialog_table_click_loads_select(dummy_bottle):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    from imgdb_app.gui import QueryDialog

    app = QApplication.instance() or QApplication([])
    dlg = QueryDialog(dummy_bottle)
    dlg.show()
    app.processEvents()
    matches = dlg.tables.findItems("images", Qt.MatchExactly)
    assert matches
    dlg._load_table(matches[0])
    app.processEvents()
    assert 'SELECT * FROM "images"' in dlg.sql.toPlainText()
    assert dlg.grid.columnCount() >= 1
    assert dlg.grid.rowCount() == 2
    dlg.close()
    app.processEvents()
