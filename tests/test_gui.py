"""Offscreen Qt checks for Image View first-open fit and Window layout."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.auth import User
from imgdb_app.files import add_image, get_image
from imgdb_app.admin import upsert_alias
from imgdb_app.gui import Main, TagEditorDialog, Viewer
from imgdb_app.nav import first_image_id
from imgdb_app.search import save_image_tags, tags_for_image


@pytest.fixture(scope="module")
def qapp():
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _admin() -> User:
    return User(user_id=1, name="Admin", is_admin=True, show_ratings="")


def _user() -> User:
    return User(user_id=2, name="Anonymous", is_admin=False, show_ratings="")


@pytest.fixture(autouse=True)
def _reset_session_prefs():
    from imgdb_app.session_dirs import reset_session_dir

    reset_session_dir()
    yield
    reset_session_dir()


def _pump(qapp, n: int = 20) -> None:
    for _ in range(n):
        qapp.processEvents()


def _wide_png(path: Path) -> None:
    Image.new("RGB", (2000, 1200), (10, 20, 30)).save(path)


def test_main_starts_on_image_view(qapp, dummy_bottle):
    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    assert win.stack.currentWidget() is win.viewer
    assert win.viewer.id_nav_visible()
    assert win.id_nav_act.isChecked()
    assert not win.viewer.tree.isHidden()
    assert win.viewer.rec is not None
    assert int(win.viewer.rec["image_id"]) == first_image_id(dummy_bottle)
    win.close()
    _pump(qapp)


def test_non_admin_keeps_tags_hides_id_nav(qapp, dummy_bottle):
    win = Main(dummy_bottle, _user())
    win.show()
    _pump(qapp)
    assert win.stack.currentWidget() is win.search_page
    assert not win.viewer.id_nav_visible()
    assert not win.id_nav_act.isChecked()
    # Tags remain part of Image View even when ID nav is off.
    assert not win.viewer.tree.isHidden()
    assert not win.viewer.tag_edit.isHidden()
    win.id_nav_act.trigger()
    _pump(qapp)
    assert win.viewer.id_nav_visible()
    assert win.stack.currentWidget() is win.viewer
    assert not win.viewer.tree.isHidden()
    win.close()
    _pump(qapp)


def test_viewer_exif_button_for_jpeg(qapp, dummy_bottle, tmp_path):
    from imgdb_app.files import read_exif

    src = tmp_path / "exif.jpg"
    im = Image.new("RGB", (40, 30), (9, 9, 9))
    exif = im.getexif()
    exif[271] = "TestMake"
    im.save(src, exif=exif)
    assert read_exif(src)
    iid = add_image(dummy_bottle, src)
    rec = get_image(dummy_bottle, iid)
    viewer = Viewer(dummy_bottle, rec, is_admin=True)
    viewer.show()
    _pump(qapp)
    assert viewer.exif_btn.isEnabled()
    assert "EXIF" in viewer.exif_btn.text()
    assert "EXIF:" in viewer.info.text()
    viewer.close()
    _pump(qapp)


def test_viewer_info_shows_original_filename(qapp, dummy_bottle, tmp_path):
    src = tmp_path / "vacation_shot.png"
    Image.new("RGB", (12, 8), (1, 2, 3)).save(src)
    iid = add_image(dummy_bottle, src)
    rec = get_image(dummy_bottle, iid)
    viewer = Viewer(dummy_bottle, rec, is_admin=True)
    viewer.show()
    _pump(qapp)
    text = viewer.info.text()
    assert f"#{iid}  vacation_shot.png" in text
    assert "hash " in text
    assert "stored " in text
    # Blob basename is the hash, not the original name.
    assert not text.startswith(rec["hash"])
    viewer.close()
    _pump(qapp)


def _show(qapp, viewer) -> None:
    viewer.resize(1000, 720)
    viewer.show()
    _pump(qapp)
    viewer._apply_fit()
    _pump(qapp)


def test_fit_screen_uses_viewport_after_first_show(qapp, dummy_bottle, tmp_path):
    big = tmp_path / "wide.png"
    _wide_png(big)
    iid = add_image(dummy_bottle, big)
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    viewer = Viewer(dummy_bottle, rec)
    _show(qapp, viewer)
    pix = viewer._pix_lab.pixmap()
    vw, vh = viewer._fit_area()
    assert vw >= 200
    assert vh >= 200
    assert pix is not None
    assert pix.width() <= vw + 2
    assert pix.height() <= vh + 2
    # old first-open path used an unlaid-out media size (often the 80px floor)
    assert pix.width() >= 200
    assert pix.width() < 2000


def test_default_scales_small_image_up_to_pane(qapp, dummy_bottle, tmp_path):
    small = tmp_path / "small.png"
    Image.new("RGB", (40, 20), (1, 2, 3)).save(small)
    iid = add_image(dummy_bottle, small)
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    viewer = Viewer(dummy_bottle, rec)
    assert viewer.actual.isChecked() is False
    _show(qapp, viewer)
    pix = viewer._pix_lab.pixmap()
    vw, vh = viewer._fit_area()
    assert pix is not None
    assert pix.width() > 40
    assert pix.height() > 20
    assert pix.width() <= vw + 2
    assert pix.height() <= vh + 2


def test_actual_size_keeps_native_pixels(qapp, dummy_bottle, tmp_path):
    small = tmp_path / "native.png"
    Image.new("RGB", (40, 20), (4, 5, 6)).save(small)
    iid = add_image(dummy_bottle, small)
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    viewer = Viewer(dummy_bottle, rec)
    _show(qapp, viewer)
    viewer.actual.setChecked(True)
    _pump(qapp)
    pix = viewer._pix_lab.pixmap()
    assert pix is not None
    assert pix.width() == 40
    assert pix.height() == 20


def test_viewer_arrow_keys_navigate_images(qapp, dummy_bottle):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    from imgdb_app.nav import last_image_id, next_image_id

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    first = int(win.viewer.rec["image_id"])
    nxt = next_image_id(dummy_bottle, first)
    assert nxt is not None
    win.viewer.setFocus()
    QTest.keyClick(win.viewer, Qt.Key_Right)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == nxt
    QTest.keyClick(win.viewer, Qt.Key_Left)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == first
    QTest.keyClick(win.viewer, Qt.Key_End)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == last_image_id(dummy_bottle)
    QTest.keyClick(win.viewer, Qt.Key_Home)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == first
    win.close()
    _pump(qapp)


def test_viewer_ctrl_g_focuses_goto_and_ctrl_f_opens_search(qapp, dummy_bottle):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    win.viewer.setFocus()
    QTest.keyClick(win.viewer, Qt.Key_G, Qt.ControlModifier)
    _pump(qapp)
    assert win.viewer.goto_edit.hasFocus()
    QTest.keyClick(win.viewer, Qt.Key_F, Qt.ControlModifier)
    _pump(qapp)
    assert win.stack.currentWidget() is win.search_page
    assert win.search.hasFocus()
    win.close()
    _pump(qapp)


def test_viewer_arrows_ignored_while_typing_tags(qapp, dummy_bottle):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    start = int(win.viewer.rec["image_id"])
    win.viewer.tag_edit.setFocus()
    QTest.keyClick(win.viewer.tag_edit, Qt.Key_Right)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == start
    win.close()
    _pump(qapp)


def test_viewer_next_past_last_stays_on_image(qapp, dummy_bottle):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    from imgdb_app.nav import last_image_id, prev_image_id

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    last = last_image_id(dummy_bottle)
    assert last is not None
    prior = prev_image_id(dummy_bottle, last)
    assert prior is not None
    win.viewer.setFocus()
    QTest.keyClick(win.viewer, Qt.Key_End)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == last
    # Past the end must not clear into the empty-bottle placeholder.
    QTest.keyClick(win.viewer, Qt.Key_Right)
    _pump(qapp)
    assert win.viewer.rec is not None
    assert int(win.viewer.rec["image_id"]) == last
    assert "No images" not in win.viewer.info.text()
    QTest.keyClick(win.viewer, Qt.Key_Left)
    _pump(qapp)
    assert int(win.viewer.rec["image_id"]) == prior
    win.close()
    _pump(qapp)


def test_viewer_zoom_in_enables_scrollbars(qapp, dummy_bottle, tmp_path):
    from PyQt5.QtCore import Qt

    big = tmp_path / "zoom.png"
    _wide_png(big)
    iid = add_image(dummy_bottle, big)
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    viewer = Viewer(dummy_bottle, rec)
    _show(qapp, viewer)
    assert viewer._zoom == 1.0
    fit_pix = viewer._pix_lab.pixmap()
    assert fit_pix is not None
    fit_w = fit_pix.width()
    viewer._zoom_in()
    _pump(qapp)
    assert viewer._zoom > 1.0
    zoomed = viewer._pix_lab.pixmap()
    assert zoomed is not None
    assert zoomed.width() > fit_w
    assert viewer._scroll is not None
    assert viewer._scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAsNeeded
    assert viewer._scroll.verticalScrollBarPolicy() == Qt.ScrollBarAsNeeded
    viewer._zoom_fit()
    _pump(qapp)
    assert viewer._zoom == 1.0
    assert viewer.actual.isChecked() is False
    assert viewer._scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff


def test_viewer_zoom_resets_on_image_change(qapp, dummy_bottle):
    from imgdb_app.nav import next_image_id

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    win.viewer._zoom_in()
    _pump(qapp)
    assert win.viewer._zoom > 1.0
    start = int(win.viewer.rec["image_id"])
    nxt = next_image_id(dummy_bottle, start)
    assert nxt is not None
    win.viewer._next()
    _pump(qapp)
    assert win.viewer._zoom == 1.0
    assert win.viewer.zoom_label.text() == "100%"
    win.close()
    _pump(qapp)


def test_search_help_dialog(qapp, dummy_bottle, monkeypatch):
    from PyQt5.QtWidgets import QDialog, QPushButton, QTextEdit

    from imgdb_app.search import SEARCH_HELP

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    assert "rating:" in win.search.placeholderText()
    menu_texts = [
        act.text().replace("&", "")
        for top in win.menuBar().actions()
        if top.menu() is not None
        for act in top.menu().actions()
    ]
    assert "Search Help…" not in menu_texts
    help_btn = next(
        b for b in win.search_page.findChildren(QPushButton) if b.text() == "?"
    )
    assert help_btn.toolTip() == "Search cheatsheet"
    seen: list[str] = []

    def _fake_exec(self):
        assert self.windowTitle() == "Search Help"
        text = self.findChild(QTextEdit)
        assert text is not None
        seen.append(text.toPlainText())
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", _fake_exec)
    help_btn.click()
    _pump(qapp)
    assert seen == [SEARCH_HELP]
    win.close()
    _pump(qapp)


def _search_toolbar_labels(page) -> list[str]:
    row = page.layout().itemAt(0).layout()
    labels = []
    for i in range(row.count()):
        widget = row.itemAt(i).widget()
        if widget is not None and hasattr(widget, "text"):
            labels.append(widget.text())
    return labels


def test_search_find_by_file_prefills_md5(qapp, dummy_bottle, tmp_path, monkeypatch):
    """Browse an existing file, fill md5:, and leave the bottle unchanged."""
    import shutil

    from PyQt5.QtWidgets import QFileDialog, QMessageBox, QPushButton

    from imgdb_app.files import file_md5
    from imgdb_app.session_dirs import (
        remember_session_dir,
        reset_session_dir,
        session_browse_dir,
    )

    reset_session_dir()
    start = tmp_path / "start"
    start.mkdir()
    remember_session_dir(start)

    row = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images ORDER BY image_id"
    ).fetchone()
    image_id, digest = int(row[0]), str(row[1])
    outside = tmp_path / "picked.png"
    shutil.copyfile(dummy_bottle.file_for(digest), outside)
    unknown = tmp_path / "unknown.bin"
    unknown.write_bytes(b"not-in-the-bottle")
    unknown_md5 = file_md5(unknown)
    before = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images ORDER BY image_id"
    ).fetchall()

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    assert _search_toolbar_labels(win.search_page) == [
        "",
        "Search",
        "?",
        "Find by file…",
        "Add File",
        "Bottle…",
    ]
    assert win.find_file_btn.toolTip().startswith("Hash an existing file")
    viewer_labels = [b.text() for b in win.viewer.findChildren(QPushButton)]
    assert "Find by file…" not in viewer_labels

    win.search.setText("zzzz")
    calls: list[tuple] = []
    answers = ["", str(outside), str(tmp_path), str(unknown)]
    warnings: list[str] = []

    def _open(*args, **kwargs):
        calls.append(args)
        return answers.pop(0), ""

    def _warn(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        warnings.append(str(text))
        return QMessageBox.Ok

    monkeypatch.setattr(QFileDialog, "getOpenFileName", _open)
    monkeypatch.setattr(QMessageBox, "warning", _warn)

    win.find_file_btn.click()
    _pump(qapp)
    assert calls[-1][1] == "Find by file"
    assert calls[-1][2] == str(session_browse_dir())
    assert Path(calls[-1][2]) == start.resolve()
    assert win.search.text() == "zzzz"
    assert session_browse_dir() == start.resolve()

    win.find_file_btn.click()
    _pump(qapp)
    assert win.search.text() == f"md5:{digest}"
    assert [h["image_id"] for h in win.hits] == [image_id]
    assert session_browse_dir() == outside.parent.resolve()
    assert warnings == []

    win.search.setText("zzzz")
    win.find_file_btn.click()
    _pump(qapp)
    assert win.search.text() == "zzzz"
    assert warnings == ["Choose an existing file."]
    assert session_browse_dir() == tmp_path.resolve()

    win.find_file_btn.click()
    _pump(qapp)
    assert win.search.text() == f"md5:{unknown_md5}"
    assert win.hits == []
    assert unknown_md5 != digest

    after = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images ORDER BY image_id"
    ).fetchall()
    assert after == before
    win.close()
    _pump(qapp)
    reset_session_dir()


def test_tag_editor_filter_loads_lone_row(qapp, dummy_bottle):
    """Filter shrink to one row must refresh the form (same index 0)."""
    iid = dummy_bottle.conn.execute(
        "SELECT image_id FROM images LIMIT 1"
    ).fetchone()[0]
    save_image_tags(dummy_bottle, iid, "alpha zebra")
    dlg = TagEditorDialog(dummy_bottle)
    dlg.show()
    _pump(qapp)
    dlg.filter_edit.setText("zebra")
    _pump(qapp)
    assert dlg.table.rowCount() == 1
    assert dlg.name_edit.text() == "zebra"
    assert dlg._selected_id is not None
    # Clicking the already-selected lone row still keeps the editor in sync.
    item = dlg.table.item(0, 0)
    assert item is not None
    dlg._item_clicked(item)
    _pump(qapp)
    assert dlg.name_edit.text() == "zebra"
    dlg.close()
    _pump(qapp)


def _tag_row(dlg: TagEditorDialog, name: str) -> int:
    for i in range(dlg.table.rowCount()):
        item = dlg.table.item(i, 0)
        if item is not None and item.text() == name:
            return i
    raise AssertionError(f"tag {name!r} not in editor table")


def test_tag_filter_by_count_includes_zero_without_deleting(qapp, dummy_bottle):
    """Count field lists tags by exact count, including 0, and does not delete."""
    from PyQt5.QtWidgets import QCheckBox, QLabel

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

    dlg = TagEditorDialog(dummy_bottle)
    dlg.show()
    _pump(qapp)

    assert dlg.findChildren(QCheckBox) == []
    assert not hasattr(dlg, "count_box")
    row_layout = dlg.filter_edit.parent().layout()
    widgets = [
        row_layout.itemAt(i).widget()
        for i in range(row_layout.count())
        if row_layout.itemAt(i).widget() is not None
    ]
    assert widgets[0] is dlg.filter_edit
    assert isinstance(widgets[1], QLabel)
    assert widgets[1].text() == "count"
    assert widgets[2] is dlg.count_edit
    assert dlg.count_edit.placeholderText() == "any"
    assert dlg.count_edit.text() == ""
    assert not dlg.table.isColumnHidden(2)
    assert dlg.table.horizontalHeaderItem(2).text() == "count"

    names = [
        dlg.table.item(i, 0).text()
        for i in range(dlg.table.rowCount())
    ]
    assert "unused_kept" in names
    assert "used_tag" in names
    row = _tag_row(dlg, "unused_kept")
    assert dlg.table.item(row, 1).text() == "Artist"
    assert dlg.table.item(row, 2).text() == "0"
    assert dlg.table.item(row, 3).text() == "old_name"

    dlg.count_edit.setText("0")
    _pump(qapp)
    assert not dlg.table.isColumnHidden(2)
    assert [
        dlg.table.item(i, 0).text() for i in range(dlg.table.rowCount())
    ] == ["unused_kept"]
    assert dlg.table.item(0, 2).text() == "0"
    assert dlg.name_edit.text() == "unused_kept"

    dlg.count_edit.setText("1")
    _pump(qapp)
    assert [
        dlg.table.item(i, 0).text() for i in range(dlg.table.rowCount())
    ] == ["used_tag"]
    assert dlg.table.item(0, 2).text() == "1"
    assert dlg.name_edit.text() == "used_tag"

    dlg.count_edit.clear()
    dlg.filter_edit.setText("old_name")
    _pump(qapp)
    assert dlg.table.rowCount() == 1
    assert dlg.table.item(0, 0).text() == "unused_kept"

    dlg.count_edit.setText("0")
    _pump(qapp)
    assert dlg.table.rowCount() == 1
    assert dlg.table.item(0, 0).text() == "unused_kept"
    assert dlg.table.item(0, 3).text() == "old_name"

    dlg.count_edit.setText("1")
    _pump(qapp)
    assert dlg.table.rowCount() == 0
    assert dlg.name_edit.text() == ""

    dlg.filter_edit.clear()
    dlg.count_edit.setText("nope")
    _pump(qapp)
    assert dlg.table.rowCount() == 0

    dlg.count_edit.clear()
    _pump(qapp)
    names = [
        dlg.table.item(i, 0).text()
        for i in range(dlg.table.rowCount())
    ]
    assert {"unused_kept", "used_tag"} <= set(names)

    kept = dummy_bottle.conn.execute(
        "SELECT count, category_id FROM tags WHERE tag_name='unused_kept'"
    ).fetchone()
    assert tuple(kept) == (0, 1)
    assert (
        dummy_bottle.conn.execute(
            "SELECT tag_id FROM tag_aliases WHERE alias='old_name'"
        ).fetchone()
        is not None
    )
    dlg.close()
    _pump(qapp)


def _select_tag(dlg: TagEditorDialog, name: str) -> None:
    for i in range(dlg.table.rowCount()):
        item = dlg.table.item(i, 0)
        if item is not None and item.text() == name:
            dlg.table.selectRow(i)
            return
    raise AssertionError(f"tag {name!r} not in editor table")


def test_tag_editor_delete_confirms_then_removes(qapp, dummy_bottle, monkeypatch):
    """No leaves the tag; Yes drops the row, aliases, and image links."""
    from PyQt5.QtWidgets import QMessageBox, QPushButton

    rows = dummy_bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id"
    ).fetchall()
    a_id, b_id = int(rows[0][0]), int(rows[1][0])
    save_image_tags(dummy_bottle, a_id, "gone stay")
    save_image_tags(dummy_bottle, b_id, "gone")
    upsert_alias(dummy_bottle, "bye", "gone")
    gone_id = int(
        dummy_bottle.conn.execute(
            "SELECT tag_id FROM tags WHERE tag_name='gone'"
        ).fetchone()[0]
    )
    dlg = TagEditorDialog(dummy_bottle)
    dlg.show()
    _pump(qapp)
    delete_btn = next(
        b for b in dlg.findChildren(QPushButton) if b.text() == "Delete tag"
    )
    seen: list[str] = []

    def _answer_no(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        seen.append(str(text))
        return QMessageBox.No

    monkeypatch.setattr(QMessageBox, "question", _answer_no)
    _select_tag(dlg, "gone")
    _pump(qapp)
    assert dlg.name_edit.text() == "gone"
    delete_btn.click()
    _pump(qapp)
    assert seen and "gone" in seen[-1]
    assert "tag row" in seen[-1]
    assert "1 alias" in seen[-1]
    assert "2 image link" in seen[-1]
    still = dummy_bottle.conn.execute(
        "SELECT 1 FROM tags WHERE tag_name='gone'"
    ).fetchone()
    assert still is not None
    assert [t[3] for t in tags_for_image(dummy_bottle, a_id)] == ["gone", "stay"]

    def _answer_yes(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        seen.append(str(text))
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", _answer_yes)
    delete_btn.click()
    _pump(qapp)
    assert "Deleted 'gone'" in dlg.status.text()
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tags WHERE tag_name='gone'"
        ).fetchone()
        is None
    )
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tag_aliases WHERE alias='bye'"
        ).fetchone()
        is None
    )
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM image_tags WHERE tag_id=?", (gone_id,)
        ).fetchone()
        is None
    )
    assert [t[3] for t in tags_for_image(dummy_bottle, a_id)] == ["stay"]
    assert tags_for_image(dummy_bottle, b_id) == []
    assert dummy_bottle.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 2
    names = [
        dlg.table.item(i, 0).text()
        for i in range(dlg.table.rowCount())
        if dlg.table.item(i, 0) is not None
    ]
    assert "gone" not in names
    assert "stay" in names
    dlg.close()
    _pump(qapp)


def _tool_button_labels(viewer) -> list[str]:
    from PyQt5.QtWidgets import QPushButton

    add = next(b for b in viewer.findChildren(QPushButton) if b.text() == "Add File")
    layout = add.parent().layout()
    labels = []
    for i in range(layout.count()):
        widget = layout.itemAt(i).widget()
        if isinstance(widget, QPushButton):
            labels.append(widget.text())
    return labels


def test_viewer_delete_confirms_then_removes(qapp, dummy_bottle, monkeypatch):
    """No keeps the image. Yes drops that file, row, and links; the gap stays."""
    from PyQt5.QtWidgets import QMessageBox, QPushButton

    rows = dummy_bottle.conn.execute(
        "SELECT image_id, hash, filename FROM images ORDER BY image_id"
    ).fetchall()
    first_id, first_hash, first_name = (int(rows[0][0]), rows[0][1], rows[0][2])
    second_id, second_hash, second_name = (int(rows[1][0]), rows[1][1], rows[1][2])
    save_image_tags(dummy_bottle, first_id, "solo shared")
    save_image_tags(dummy_bottle, second_id, "shared")
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('unused', 0, 1, 0)"
    )
    dummy_bottle.conn.commit()
    first_path = dummy_bottle.file_for(first_hash)
    second_path = dummy_bottle.file_for(second_hash)
    thumb = dummy_bottle.thumb_for(first_hash)
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"thumb")
    try:
        seq_before = dummy_bottle.conn.execute(
            "SELECT name, seq FROM sqlite_sequence ORDER BY name"
        ).fetchall()
    except Exception:
        seq_before = []

    changed: list[int] = []
    rec = get_image(dummy_bottle, first_id)
    viewer = Viewer(dummy_bottle, rec, on_changed=lambda: changed.append(1))
    viewer.show()
    _pump(qapp)
    labels = _tool_button_labels(viewer)
    assert labels[:6] == [
        "Add File",
        "Replace File",
        "Save File",
        "Transfer…",
        "Open File",
        "Delete",
    ]
    delete_btn = next(b for b in viewer.findChildren(QPushButton) if b.text() == "Delete")
    add_btn = next(b for b in viewer.findChildren(QPushButton) if b.text() == "Add File")
    assert delete_btn.parent() is add_btn.parent()

    questions: list[tuple[str, object]] = []
    answers = [QMessageBox.No, QMessageBox.Yes, QMessageBox.Yes]

    def _question(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        default = args[4] if len(args) > 4 else kwargs.get("defaultButton")
        questions.append((str(text), default))
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "question", _question)
    delete_btn.click()
    _pump(qapp)
    assert questions[-1][1] == QMessageBox.No
    assert f"#{first_id}" in questions[-1][0]
    assert first_name in questions[-1][0]
    assert "image file" in questions[-1][0]
    assert "tag links" in questions[-1][0]
    assert int(viewer.rec["image_id"]) == first_id
    assert first_path.is_file() and second_path.is_file() and thumb.is_file()
    assert get_image(dummy_bottle, first_id) is not None
    assert changed == []
    assert [t[3] for t in tags_for_image(dummy_bottle, first_id)] == ["shared", "solo"]

    delete_btn.click()
    _pump(qapp)
    assert questions[-1][1] == QMessageBox.No
    assert int(viewer.rec["image_id"]) == second_id
    assert viewer.rec["filename"] == second_name
    assert get_image(dummy_bottle, first_id) is None
    assert not first_path.exists()
    assert not thumb.exists()
    assert second_path.is_file()
    assert get_image(dummy_bottle, second_id)["hash"] == second_hash
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM image_tags WHERE image_id=?", (first_id,)
        ).fetchone()
        is None
    )
    assert [t[3] for t in tags_for_image(dummy_bottle, second_id)] == ["shared"]
    counts = {
        name: count
        for name, count in dummy_bottle.conn.execute(
            "SELECT tag_name, count FROM tags"
        )
    }
    assert counts["solo"] == 0
    assert counts["shared"] == 1
    assert counts["unused"] == 0
    assert changed == [1]
    ids = [
        row[0]
        for row in dummy_bottle.conn.execute(
            "SELECT image_id FROM images ORDER BY image_id"
        )
    ]
    assert ids == [second_id]
    assert first_id not in ids
    try:
        seq_after = dummy_bottle.conn.execute(
            "SELECT name, seq FROM sqlite_sequence ORDER BY name"
        ).fetchall()
    except Exception:
        seq_after = []
    assert seq_after == seq_before

    delete_btn.click()
    _pump(qapp)
    assert viewer.rec is None
    assert "No images in this bottle." in viewer.info.text()
    assert get_image(dummy_bottle, second_id) is None
    assert not second_path.exists()
    counts = {
        name: count
        for name, count in dummy_bottle.conn.execute(
            "SELECT tag_name, count FROM tags"
        )
    }
    assert counts["solo"] == 0
    assert counts["shared"] == 0
    assert counts["unused"] == 0
    assert {"solo", "shared", "unused"} <= set(counts)
    assert dummy_bottle.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 0
    assert (dummy_bottle.base / "imgdb.ini").is_file()
    asked = len(questions)
    delete_btn.click()
    _pump(qapp)
    assert len(questions) == asked
    viewer.close()
    _pump(qapp)


def test_video_overlay_controls(qapp, tmp_path):
    pytest.importorskip("PyQt5.QtMultimedia")
    pytest.importorskip("PyQt5.QtMultimediaWidgets")
    from imgdb_app.gui import VideoHost

    assert VideoHost._fmt_ms(0) == "0:00"
    assert VideoHost._fmt_ms(65_000) == "1:05"
    assert VideoHost._fmt_ms(3_661_000) == "1:01:01"
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"")
    try:
        host = VideoHost(clip)
    except Exception as exc:
        pytest.skip(f"multimedia unavailable: {exc}")
    host.resize(640, 360)
    host.show()
    _pump(qapp)
    assert host.play_btn.text() == "Play"
    assert host.seek.minimum() == 0
    assert host.volume.value() == 80
    host.toggle_pause()
    _pump(qapp)
    assert host.play_btn.text() in ("Play", "Pause")
    host.stop()
    host.close()
    _pump(qapp)


def test_transfer_dialog_remembers_session_dest(qapp, tmp_path, monkeypatch):
    from imgdb_app.bottle import create_bottle, save_master_settings
    from imgdb_app.gui import TransferDialog
    from imgdb_app.session_dirs import (
        remember_session_transfer_dest,
        remember_session_transfer_options,
        reset_session_dir,
        session_transfer_dest,
        session_transfer_options,
    )

    reset_session_dir()
    lib = tmp_path / "lib"
    lib.mkdir()
    cfg = tmp_path / "imgdb.master.ini"
    monkeypatch.setenv("IMGDB_LIBRARY_ROOT", str(lib))
    monkeypatch.setenv("IMGDB_MASTER_CONFIG", str(cfg))
    save_master_settings(lib, ["src", "dest_a", "dest_b"], cfg)
    src = create_bottle("src", root=lib)
    dest_a = create_bottle("dest_a", root=lib)
    dest_b = create_bottle("dest_b", root=lib)
    dest_a_path = dest_a.base.resolve()
    dest_b_path = dest_b.base.resolve()
    dest_a.close()
    dest_b.close()
    png = tmp_path / "t.png"
    Image.new("RGB", (4, 4), (1, 1, 1)).save(png)
    iid = add_image(src, png)

    # Without memory, first listed dest (dest_a) is selected; checks off.
    dlg = TransferDialog(src, iid)
    _pump(qapp)
    assert dlg._current_dest() is not None
    assert dlg._current_dest().base.resolve() == dest_a_path
    assert not dlg.delete_box.isChecked()
    assert not dlg.generate_box.isChecked()
    dlg.reject()
    _pump(qapp)

    remember_session_transfer_dest(dest_b_path)
    remember_session_transfer_options(delete_source=True, generate_tags=True)
    assert session_transfer_dest() == dest_b_path
    assert session_transfer_options() == (True, True)
    dlg2 = TransferDialog(src, iid)
    _pump(qapp)
    assert dlg2._current_dest().base.resolve() == dest_b_path
    assert dlg2.delete_box.isChecked()
    assert dlg2.generate_box.isChecked()
    dlg2.delete_box.setChecked(False)
    dlg2._ok()
    _pump(qapp)
    assert session_transfer_dest() == dest_b_path
    assert session_transfer_options() == (False, True)
    src.close()
    reset_session_dir()


def test_import_folder_root_toggles_and_delete_confirm(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    """Parent stays the root, preview checks leave files out, delete asks first."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportFolderDialog
    from imgdb_app.session_dirs import reset_session_dir

    reset_session_dir()
    infos: list[str] = []
    questions: list[tuple[str, object]] = []
    answers = [QMessageBox.No, QMessageBox.Yes]

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    def _question(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        default = args[4] if len(args) > 4 else kwargs.get("defaultButton")
        questions.append((str(text), default))
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "information", _info)
    monkeypatch.setattr(QMessageBox, "question", _question)

    parent = tmp_path / "incoming"
    keep = parent / "first_sub" / "keep.png"
    leave = parent / "other" / "leave.png"
    keep.parent.mkdir(parents=True, exist_ok=True)
    leave.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (11, 11, 11)).save(keep)
    Image.new("RGB", (8, 8), (12, 12, 12)).save(leave)

    dlg = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg.show()
    _pump(qapp)
    assert dlg.delete_inputs_box.isChecked() is False
    dlg.path_edit.setText(str(parent))
    dlg._reload_segments()
    _pump(qapp)
    by = {box.text(): box.isChecked() for box in dlg._segment_boxes}
    assert by["incoming"] is False
    assert by["first_sub"] is True
    assert by["other"] is True
    texts = [box.text() for box in dlg._segment_boxes]
    assert texts.index("incoming") < texts.index("first_sub")
    assert texts.index("incoming") < texts.index("other")
    found = False
    for i in range(dlg.preview.count()):
        item = dlg.preview.item(i)
        if item.text().startswith("other/leave.png"):
            item.setCheckState(Qt.Unchecked)
            found = True
    assert found
    assert "1 of 2" in dlg.status.text()
    dlg._import()
    _pump(qapp)
    assert questions == []
    assert keep.is_file() and leave.is_file()
    names = [
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    ]
    assert "keep.png" in names
    assert "leave.png" not in names
    assert infos and "left out 1" in infos[-1]
    assert "Added 1" in infos[-1]
    dlg.close()
    _pump(qapp)

    no_dir = tmp_path / "keep-inputs"
    no_a = no_dir / "painter" / "chapter" / "no.png"
    no_b = no_dir / "painter" / "sketch" / "also.png"
    no_a.parent.mkdir(parents=True)
    no_b.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (13, 13, 13)).save(no_a)
    Image.new("RGB", (8, 8), (15, 15, 15)).save(no_b)
    names_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    }
    tags_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    infos_before = len(infos)
    dlg_no = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg_no.path_edit.setText(str(no_dir))
    dlg_no._reload_segments()
    dlg_no.extra_tags_edit.setText("batchtag")
    dlg_no.delete_inputs_box.setChecked(True)
    dlg_no._import()
    _pump(qapp)
    assert questions and questions[-1][1] == QMessageBox.No
    assert "Delete 2 imported input file" in questions[-1][0]
    assert no_a.is_file() and no_b.is_file()
    names_after_no = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    }
    tags_after_no = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    assert names_after_no == names_before
    assert "no.png" not in names_after_no and "also.png" not in names_after_no
    assert tags_after_no == tags_before
    for sub in ("painter", "chapter", "sketch"):
        assert sub not in tags_after_no
    assert dlg_no.result is None
    assert dlg_no.status.text() == "Import cancelled."
    assert len(infos) == infos_before
    assert dlg_no._buttons.isEnabled()
    dlg_no.close()
    _pump(qapp)

    yes_dir = tmp_path / "drop-inputs"
    yes_file = yes_dir / "solo" / "yes.png"
    yes_file.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (14, 14, 14)).save(yes_file)
    dlg_yes = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg_yes.path_edit.setText(str(yes_dir))
    dlg_yes._reload_segments()
    dlg_yes.delete_inputs_box.setChecked(True)
    dlg_yes._import()
    _pump(qapp)
    assert questions[-1][1] == QMessageBox.No
    assert "Delete 1 imported input file" in questions[-1][0]
    assert not yes_file.exists()
    assert "deleted 1 input file" in infos[-1]
    stored = dummy_bottle.conn.execute(
        "SELECT hash FROM images WHERE filename='yes.png'"
    ).fetchone()
    assert stored is not None
    assert dummy_bottle.file_for(stored[0]).is_file()
    yes_id = int(
        dummy_bottle.conn.execute(
            "SELECT image_id FROM images WHERE filename='yes.png'"
        ).fetchone()[0]
    )
    assert "solo" in [t[3] for t in tags_for_image(dummy_bottle, yes_id)]
    dlg_yes.close()
    _pump(qapp)
    reset_session_dir()


def test_import_no_button_cancels_nested_subdirectory_import(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    """Clicking the dialog's No button, not a mocked return, cancels a nested import."""
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QMessageBox, QPushButton

    import imgdb_app.gui as gui_mod
    from imgdb_app.gui import ImportFolderDialog

    nested = tmp_path / "tree" / "artist" / "album" / "track.png"
    nested.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (21, 22, 23)).save(nested)
    names_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    }
    tags_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    dlg = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg.path_edit.setText(str(tmp_path / "tree"))
    dlg._reload_segments()
    dlg.delete_inputs_box.setChecked(True)

    real_import = gui_mod.import_folder

    def _import_then_arm(*args, **kwargs):
        result = real_import(*args, **kwargs)

        def click_no():
            box = qapp.activeModalWidget()
            assert isinstance(box, QMessageBox)
            button = next(
                b
                for b in box.findChildren(QPushButton)
                if b.text().replace("&", "") == "No"
            )
            assert button.isDefault()
            button.click()

        QTimer.singleShot(0, click_no)
        return result

    monkeypatch.setattr(gui_mod, "import_folder", _import_then_arm)
    dlg._import()
    _pump(qapp)
    assert nested.is_file()
    assert dlg.result is None
    assert dlg.status.text() == "Import cancelled."
    assert {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    } == names_before
    tags_after = {
        row[0] for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    assert tags_after == tags_before
    assert "artist" not in tags_after and "album" not in tags_after
    dlg.close()
    _pump(qapp)


def test_import_no_undoes_subdirectory_tags_on_existing_image(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    """No drops a subdirectory tag merged onto an existing hash and keeps the file."""
    import shutil

    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportFolderDialog

    row = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images ORDER BY image_id LIMIT 1"
    ).fetchone()
    image_id, digest = int(row[0]), row[1]
    save_image_tags(dummy_bottle, image_id, "keepme")
    src = dummy_bottle.file_for(digest)
    nested = tmp_path / "dupes" / "from_sub" / "copy.png"
    nested.parent.mkdir(parents=True)
    shutil.copy(src, nested)

    infos: list[str] = []
    answers = [QMessageBox.No, QMessageBox.Yes]

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    def _question(*args, **kwargs):
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "information", _info)
    monkeypatch.setattr(QMessageBox, "question", _question)

    dlg = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg.path_edit.setText(str(tmp_path / "dupes"))
    dlg._reload_segments()
    dlg.dup_box.setChecked(True)
    dlg.delete_inputs_box.setChecked(True)
    dlg._import()
    _pump(qapp)
    assert nested.is_file()
    assert dlg.result is None
    assert [t[3] for t in tags_for_image(dummy_bottle, image_id)] == ["keepme"]
    assert (
        dummy_bottle.conn.execute(
            "SELECT 1 FROM tags WHERE tag_name='from_sub'"
        ).fetchone()
        is None
    )
    dlg.close()
    _pump(qapp)

    dlg_yes = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg_yes.path_edit.setText(str(tmp_path / "dupes"))
    dlg_yes._reload_segments()
    dlg_yes.dup_box.setChecked(True)
    dlg_yes.delete_inputs_box.setChecked(True)
    dlg_yes._import()
    _pump(qapp)
    assert not nested.exists()
    assert "tagged existing 1" in infos[-1]
    assert "deleted 1 input file" in infos[-1]
    names = [t[3] for t in tags_for_image(dummy_bottle, image_id)]
    assert names == ["from_sub", "keepme"]
    assert dummy_bottle.file_for(digest).is_file()
    dlg_yes.close()
    _pump(qapp)


def test_readable_tag_color_holds_contrast(qapp):
    from PyQt5.QtGui import QColor

    from imgdb_app.gui import _contrast_ratio, _readable_on

    white = QColor("#ffffff")
    black = QColor("#000000")
    yellow = QColor("#cccc00")
    blue = QColor("#1a5fbf")
    on_white = _readable_on(yellow, white)
    assert on_white.name() != yellow.name()
    assert _contrast_ratio(on_white, white) >= 3.0
    assert _readable_on(blue, white).name() == blue.name()
    assert _readable_on(yellow, black).name() == yellow.name()
    on_black = _readable_on(blue, black)
    assert _contrast_ratio(on_black, black) >= 3.0


def _label_texts(layout):
    from PyQt5.QtWidgets import QLabel

    texts = []
    for i in range(layout.count()):
        widget = layout.itemAt(i).widget()
        if isinstance(widget, QLabel):
            texts.append(widget.text())
    return texts


def _preview_tags(dlg, prefix: str) -> str:
    for i in range(dlg.preview.count()):
        text = dlg.preview.item(i).text()
        if text.startswith(prefix):
            return text.split("→", 1)[1]
    raise AssertionError(prefix)


def test_import_folder_separates_lists_and_colors_existing_tags(
    qapp, dummy_bottle, tmp_path
):
    """Directory tokens, then subdirectory names; existing tags are colored."""
    from PyQt5.QtGui import QColor, QPalette

    from imgdb_app.gui import ImportFolderDialog, _readable_on

    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('incoming', 0, 1, 1)"
    )
    dummy_bottle.conn.execute(
        """
        INSERT INTO tag_categories(
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (9, 'Character', 'Characters', 'character', '#1a5fbf')
        """
    )
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('first_sub', 0, 1, 9)"
    )
    first_id = dummy_bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name='first_sub'"
    ).fetchone()[0]
    dummy_bottle.conn.execute(
        "INSERT INTO tag_aliases(alias, tag_id) VALUES ('onegirl', ?)",
        (first_id,),
    )
    dummy_bottle.conn.commit()

    parent = tmp_path / "incoming"
    keep = parent / "first_sub" / "keep.png"
    alias = parent / "onegirl" / "alias.png"
    leave = parent / "other" / "leave.png"
    for path, color in (
        (keep, (11, 11, 11)),
        (alias, (12, 12, 12)),
        (leave, (13, 13, 13)),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), color).save(path)

    dlg = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg.show()
    dlg.path_edit.setText(str(parent))
    dlg._reload_segments()
    dlg.layout().activate()
    _pump(qapp)

    assert dlg.path_group.title() == "Directory tokens"
    assert dlg.sub_group.title() == "Subdirectory names"
    assert "both lists" in dlg.existing_tag_note.text()
    assert "already exist as tags" in dlg.existing_tag_note.text()
    labels = [w.text() for w in dlg.findChildren(type(dlg.existing_tag_note))]
    assert any("Path of the chosen folder" in text for text in labels)
    assert any("Folders under the chosen folder" in text for text in labels)
    order = dlg.layout()
    assert order.indexOf(dlg.existing_tag_note) < order.indexOf(dlg.path_group)
    assert order.indexOf(dlg.path_group) < order.indexOf(dlg.sub_group)
    assert dlg.path_group.geometry().y() < dlg.sub_group.geometry().y()
    assert "/" in _label_texts(dlg.path_row)
    assert "/" not in _label_texts(dlg.sub_col)

    path_names = [box.text() for box in dlg._path_boxes]
    sub_names = [box.text() for box in dlg._subdir_boxes]
    assert "incoming" in path_names
    assert sub_names == ["first_sub", "onegirl", "other"]
    assert set(path_names).isdisjoint(sub_names)
    assert dlg._segment_boxes == dlg._path_boxes + dlg._subdir_boxes
    assert all(not box.isChecked() for box in dlg._path_boxes)
    assert all(box.isChecked() for box in dlg._subdir_boxes)

    by_path = {box.text(): box for box in dlg._path_boxes}
    by_sub = {box.text(): box for box in dlg._subdir_boxes}
    background = dlg.palette().color(QPalette.Window)

    def _shown(box, raw: str) -> None:
        assert box.property("existingTag") is True
        assert box.property("existingTagColor") == raw
        display = _readable_on(QColor(raw), background).name()
        assert box.property("existingTagDisplay") == display
        assert display in box.styleSheet()
        assert "Already a tag in this bottle" in box.toolTip()

    _shown(by_path["incoming"], "#cccc00")
    _shown(by_sub["first_sub"], "#1a5fbf")
    _shown(by_sub["onegirl"], "#1a5fbf")
    for box in dlg._path_boxes:
        if box.text() != "incoming":
            assert box.property("existingTag") is False
            assert box.styleSheet() == ""
            assert "Already a tag" not in box.toolTip()
    assert by_sub["other"].property("existingTag") is False
    assert by_sub["other"].styleSheet() == ""
    assert by_sub["other"].toolTip() == "Tag"

    assert "first_sub" in _preview_tags(dlg, "first_sub/keep.png")
    assert "incoming" not in _preview_tags(dlg, "first_sub/keep.png")
    assert "onegirl" not in _preview_tags(dlg, "first_sub/keep.png")
    assert "onegirl" in _preview_tags(dlg, "onegirl/alias.png")
    by_path["incoming"].setChecked(True)
    _pump(qapp)
    assert "incoming" in _preview_tags(dlg, "first_sub/keep.png")
    assert "incoming" in _preview_tags(dlg, "other/leave.png")
    by_sub["first_sub"].setChecked(False)
    _pump(qapp)
    kept = _preview_tags(dlg, "first_sub/keep.png")
    assert "first_sub" not in kept
    assert "incoming" in kept
    assert "Masked" in by_sub["first_sub"].toolTip()
    assert "Already a tag in this bottle" in by_sub["first_sub"].toolTip()
    dlg.close()
    _pump(qapp)

    flat = tmp_path / "flat"
    flat.mkdir()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(flat / "a.png")
    dlg_flat = ImportFolderDialog(dummy_bottle, user_id=1)
    dlg_flat.path_edit.setText(str(flat))
    dlg_flat._reload_segments()
    _pump(qapp)
    assert dlg_flat._subdir_boxes == []
    assert dlg_flat._path_boxes
    assert all(not box.isChecked() for box in dlg_flat._path_boxes)
    assert "(no subdirectories)" in _label_texts(dlg_flat.sub_col)
    dlg_flat.close()
    _pump(qapp)


def test_import_dialog_defaults_to_single_file_and_offers_three_modes(
    qapp, dummy_bottle
):
    from imgdb_app.gui import ImportDialog

    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.show()
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FILE
    assert dlg.mode_file.isChecked()
    assert not dlg.mode_folder.isChecked()
    assert not dlg.mode_filename.isChecked()
    dlg.close()
    _pump(qapp)

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    menu_texts = [
        act.text().replace("&", "")
        for top in win.menuBar().actions()
        if top.menu() is not None
        for act in top.menu().actions()
    ]
    assert "Import…" not in menu_texts
    assert "Import Folder…" not in menu_texts
    assert "Tools" not in [
        act.text().replace("&", "") for act in win.menuBar().actions()
    ]
    win.close()
    _pump(qapp)


def test_add_opens_import_dialog_defaulting_to_single_file(
    qapp, dummy_bottle, monkeypatch
):
    from PyQt5.QtWidgets import QDialog, QPushButton

    from imgdb_app.gui import ImportDialog

    opened: list[str] = []

    def _exec(self):
        opened.append(self.current_mode())
        assert self.windowTitle() == "Import"
        assert self.mode_file.isChecked()
        assert self.mode_folder.isEnabled()
        assert self.mode_filename.isEnabled()
        return QDialog.Rejected

    monkeypatch.setattr(ImportDialog, "exec_", _exec)

    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    add = next(
        b for b in win.search_page.findChildren(QPushButton) if b.text() == "Add File"
    )
    add.click()
    _pump(qapp)
    viewer_add = next(
        b for b in win.viewer.findChildren(QPushButton) if b.text() == "Add File"
    )
    viewer_add.click()
    _pump(qapp)
    assert opened == [ImportDialog.MODE_FILE, ImportDialog.MODE_FILE]
    win.close()
    _pump(qapp)


def test_import_single_file_adds_without_filename_tags(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    infos: list[str] = []

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    monkeypatch.setattr(QMessageBox, "information", _info)
    path = tmp_path / "yande.re 7 solo long_hair.png"
    Image.new("RGB", (8, 8), (31, 32, 33)).save(path)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.file_edit.setText(str(path))
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    assert dlg.result.added_count == 1
    iid = dlg.result.added[0][1]
    assert tags_for_image(dummy_bottle, iid) == []
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == path.name
    assert infos and "Added 1" in infos[-1]
    dlg.close()
    _pump(qapp)


def test_import_filename_tags_toggle_redo_and_uncheck_all(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    infos: list[str] = []

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    monkeypatch.setattr(QMessageBox, "information", _info)
    dummy_bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) "
        "VALUES ('solo', 0, 1, 1)"
    )
    dummy_bottle.conn.commit()

    path = tmp_path / "yande.re 428425 adachi_shingo heels solo.png"
    Image.new("RGB", (8, 8), (41, 42, 43)).save(path)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.show()
    dlg.mode_filename.setChecked(True)
    dlg.filename_edit.setText(str(path))
    dlg._reload_filename_tags()
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FILENAME
    by = {box.text(): box for box in dlg._filename_boxes}
    assert list(by) == ["adachi_shingo", "heels", "solo"]
    assert all(box.isChecked() for box in dlg._filename_boxes)
    assert "Board-style filename" in dlg.filename_note.text()
    assert by["solo"].property("existingTag") is True
    by["heels"].setChecked(False)
    _pump(qapp)
    assert dlg.filename_checks() == [
        ("adachi_shingo", True),
        ("heels", False),
        ("solo", True),
    ]
    dlg.uncheck_all_btn.click()
    _pump(qapp)
    assert all(not box.isChecked() for box in dlg._filename_boxes)
    dlg.redo_btn.click()
    _pump(qapp)
    assert all(box.isChecked() for box in dlg._filename_boxes)
    by = {box.text(): box for box in dlg._filename_boxes}
    by["heels"].setChecked(False)
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    iid = dlg.result.added[0][1]
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["adachi_shingo", "solo"]
    assert "heels" not in names
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == path.name
    dlg.close()
    _pump(qapp)


def test_unchecked_filename_tag_stays_off_after_path_focus_and_import(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    """Uncheck must survive leaving the path field; Import applies only checked tags."""
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok
    )
    path = tmp_path / "yande.re 77 solo heels long_hair.png"
    Image.new("RGB", (8, 8), (71, 72, 73)).save(path)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.show()
    dlg.mode_filename.setChecked(True)
    dlg.filename_edit.setText(str(path))
    dlg._reload_filename_tags()
    _pump(qapp)
    dlg.filename_edit.setFocus()
    _pump(qapp)
    heels = next(box for box in dlg._filename_boxes if box.text() == "heels")
    QTest.mouseClick(heels, Qt.LeftButton, pos=QPoint(8, 8))
    _pump(qapp)
    dlg.filename_edit.editingFinished.emit()
    _pump(qapp)
    assert dlg.filename_checks() == [
        ("solo", True),
        ("heels", False),
        ("long_hair", True),
    ]
    assert dlg.status.text().startswith("2 of 3")
    dlg._buttons.button(dlg._buttons.Ok).click()
    _pump(qapp)
    assert dlg.result is not None
    iid = dlg.result.added[0][1]
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["long_hair", "solo"]
    assert "heels" not in names
    dlg.close()
    _pump(qapp)


def test_filename_tag_import_delete_after_success_asks_first(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    """Filename-tag import can delete the source; default off; No cancels."""
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    infos: list[str] = []
    questions: list[tuple[str, object]] = []
    answers = [QMessageBox.No, QMessageBox.Yes]

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    def _question(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        default = args[4] if len(args) > 4 else kwargs.get("defaultButton")
        questions.append((str(text), default))
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "information", _info)
    monkeypatch.setattr(QMessageBox, "question", _question)

    keep = tmp_path / "yande.re 11 solo heels.png"
    Image.new("RGB", (8, 8), (81, 82, 83)).save(keep)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.mode_filename.setChecked(True)
    dlg.filename_edit.setText(str(keep))
    dlg._reload_filename_tags()
    _pump(qapp)
    assert dlg.delete_inputs_box.isChecked() is False
    assert dlg.dup_box.isChecked() is False
    dlg._import()
    _pump(qapp)
    assert keep.is_file()
    assert questions == []
    assert dlg.result is not None
    dlg.close()
    _pump(qapp)

    cancel = tmp_path / "yande.re 12 fox_girl tail.png"
    Image.new("RGB", (8, 8), (84, 85, 86)).save(cancel)
    names_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    }
    tags_before = {
        row[0] for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    dlg_no = ImportDialog(dummy_bottle, user_id=1)
    dlg_no.mode_filename.setChecked(True)
    dlg_no.filename_edit.setText(str(cancel))
    dlg_no._reload_filename_tags()
    dlg_no.delete_inputs_box.setChecked(True)
    dlg_no._import()
    _pump(qapp)
    assert questions and questions[-1][1] == QMessageBox.No
    assert "Delete 1 imported input file" in questions[-1][0]
    assert cancel.is_file()
    assert dlg_no.result is None
    assert dlg_no.status.text() == "Import cancelled."
    assert {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    } == names_before
    tags_after_no = {
        row[0] for row in dummy_bottle.conn.execute("SELECT tag_name FROM tags")
    }
    assert tags_after_no == tags_before
    assert "fox_girl" not in tags_after_no
    dlg_no.close()
    _pump(qapp)

    drop = tmp_path / "yande.re 13 blue_eyes smile.png"
    Image.new("RGB", (8, 8), (87, 88, 89)).save(drop)
    dlg_yes = ImportDialog(dummy_bottle, user_id=1)
    dlg_yes.mode_filename.setChecked(True)
    dlg_yes.filename_edit.setText(str(drop))
    dlg_yes._reload_filename_tags()
    by = {box.text(): box for box in dlg_yes._filename_boxes}
    by["smile"].setChecked(False)
    dlg_yes.delete_inputs_box.setChecked(True)
    dlg_yes._import()
    _pump(qapp)
    assert questions[-1][1] == QMessageBox.No
    assert not drop.exists()
    assert dlg_yes.result is not None
    iid = dlg_yes.result.added[0][1]
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["blue_eyes"]
    assert "smile" not in names
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert dummy_bottle.file_for(rec["hash"]).is_file()
    assert "deleted 1 input file" in infos[-1]
    dlg_yes.close()
    _pump(qapp)


def test_import_filename_plain_name_starts_off_and_still_imports(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok
    )
    path = tmp_path / "vacation_shot.png"
    Image.new("RGB", (8, 8), (51, 52, 53)).save(path)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.mode_filename.setChecked(True)
    dlg.filename_edit.setText(str(path))
    dlg._reload_filename_tags()
    _pump(qapp)
    assert [box.text() for box in dlg._filename_boxes] == ["vacation", "shot"]
    assert all(not box.isChecked() for box in dlg._filename_boxes)
    assert "not a board-style tag dump" in dlg.filename_note.text()
    assert "Uncheck all" in dlg.filename_note.text()
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    iid = dlg.result.added[0][1]
    assert tags_for_image(dummy_bottle, iid) == []
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == "vacation_shot.png"
    dlg.close()
    _pump(qapp)

    tagged = tmp_path / "night_walk.png"
    Image.new("RGB", (8, 8), (54, 55, 56)).save(tagged)
    dlg2 = ImportDialog(dummy_bottle, user_id=1)
    dlg2.mode_filename.setChecked(True)
    dlg2.filename_edit.setText(str(tagged))
    dlg2._reload_filename_tags()
    dlg2._filename_boxes[0].setChecked(True)
    dlg2._import()
    _pump(qapp)
    iid2 = dlg2.result.added[0][1]
    assert [t[3] for t in tags_for_image(dummy_bottle, iid2)] == ["night"]
    dlg2.close()
    _pump(qapp)


def test_import_dialog_folder_mode_keeps_directory_tokens(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok
    )
    parent = tmp_path / "incoming"
    keep = parent / "first_sub" / "keep.png"
    keep.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (61, 62, 63)).save(keep)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.show()
    dlg.mode_folder.setChecked(True)
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FOLDER
    folder = dlg.folder_dlg
    folder.path_edit.setText(str(parent))
    folder._reload_segments()
    _pump(qapp)
    by = {box.text(): box.isChecked() for box in folder._segment_boxes}
    assert by["incoming"] is False
    assert by["first_sub"] is True
    assert folder.path_group.title() == "Directory tokens"
    assert folder.sub_group.title() == "Subdirectory names"
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    iid = dlg.result.added[0][1]
    assert "first_sub" in [t[3] for t in tags_for_image(dummy_bottle, iid)]
    dlg.close()
    _pump(qapp)


def test_import_dialog_keeps_shared_options_when_switching_modes(
    qapp, dummy_bottle
):
    from imgdb_app.gui import ImportDialog

    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.show()
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FILE
    assert dlg.dup_box.isChecked() is False
    assert dlg.delete_inputs_box.isChecked() is False
    dlg.extra_tags_edit.setText("sharedtag")
    dlg.dup_box.setChecked(True)
    dlg.delete_inputs_box.setChecked(True)
    dlg.mode_folder.setChecked(True)
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FOLDER
    assert dlg.extra_tags_edit.text() == "sharedtag"
    assert dlg.dup_box.isChecked() is True
    assert dlg.delete_inputs_box.isChecked() is True
    assert dlg.folder_dlg.extra_tags_edit.text() == "sharedtag"
    assert dlg.folder_dlg.dup_box.isChecked() is True
    assert dlg.folder_dlg.delete_inputs_box.isChecked() is True
    dlg.mode_filename.setChecked(True)
    _pump(qapp)
    assert dlg.current_mode() == ImportDialog.MODE_FILENAME
    assert dlg.extra_tags_edit.text() == "sharedtag"
    assert dlg.dup_box.isChecked() is True
    assert dlg.delete_inputs_box.isChecked() is True
    dlg.mode_file.setChecked(True)
    _pump(qapp)
    assert dlg.extra_tags_edit.text() == "sharedtag"
    assert dlg.dup_box.isChecked() is True
    assert dlg.delete_inputs_box.isChecked() is True
    dlg.close()
    _pump(qapp)


def test_import_dialog_restores_last_mode_and_shared_options(
    qapp, dummy_bottle, monkeypatch
):
    from PyQt5.QtWidgets import QDialog, QPushButton

    from imgdb_app.gui import ImportDialog
    from imgdb_app.session_dirs import session_import_prefs

    first = ImportDialog(dummy_bottle, user_id=1)
    first.show()
    first.mode_filename.setChecked(True)
    first.dup_box.setChecked(True)
    first.delete_inputs_box.setChecked(True)
    first.close()
    _pump(qapp)
    assert session_import_prefs() == ("filename", True, True)

    second = ImportDialog(dummy_bottle, user_id=1)
    second.show()
    _pump(qapp)
    assert second.current_mode() == ImportDialog.MODE_FILENAME
    assert second.dup_box.isChecked() is True
    assert second.delete_inputs_box.isChecked() is True
    second.close()
    _pump(qapp)

    opened: list[str] = []

    def _exec(self):
        opened.append(self.current_mode())
        assert self.dup_box.isChecked() is True
        assert self.delete_inputs_box.isChecked() is True
        return QDialog.Rejected

    monkeypatch.setattr(ImportDialog, "exec_", _exec)
    win = Main(dummy_bottle, _admin())
    win.show()
    _pump(qapp)
    add = next(
        b for b in win.search_page.findChildren(QPushButton) if b.text() == "Add File"
    )
    add.click()
    _pump(qapp)
    assert opened == [ImportDialog.MODE_FILENAME]
    win.close()
    _pump(qapp)


def test_single_file_import_applies_tags_duplicate_and_delete(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    import shutil

    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    infos: list[str] = []
    questions: list[tuple[str, object]] = []
    answers = [QMessageBox.No, QMessageBox.Yes]

    def _info(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        infos.append(str(text))
        return QMessageBox.Ok

    def _question(*args, **kwargs):
        text = args[2] if len(args) > 2 else kwargs.get("text", "")
        default = args[4] if len(args) > 4 else kwargs.get("defaultButton")
        questions.append((str(text), default))
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "information", _info)
    monkeypatch.setattr(QMessageBox, "question", _question)

    tagged = tmp_path / "plain_shot.png"
    Image.new("RGB", (8, 8), (91, 92, 93)).save(tagged)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.file_edit.setText(str(tagged))
    dlg.extra_tags_edit.setText("solo heels")
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    iid = dlg.result.added[0][1]
    assert [t[3] for t in tags_for_image(dummy_bottle, iid)] == ["heels", "solo"]
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == "plain_shot.png"
    dlg.close()
    _pump(qapp)

    row = dummy_bottle.conn.execute(
        "SELECT image_id, hash FROM images WHERE filename='plain_shot.png'"
    ).fetchone()
    image_id, digest = int(row[0]), row[1]
    dup_path = tmp_path / "copy_of_plain.png"
    shutil.copy(dummy_bottle.file_for(digest), dup_path)
    skip = ImportDialog(dummy_bottle, user_id=1)
    skip.file_edit.setText(str(dup_path))
    skip.extra_tags_edit.setText("long_hair")
    skip._import()
    _pump(qapp)
    assert skip.result is not None
    assert skip.result.skipped_dup
    assert "long_hair" not in [t[3] for t in tags_for_image(dummy_bottle, image_id)]
    skip.close()
    _pump(qapp)

    tagged_dup = ImportDialog(dummy_bottle, user_id=1)
    tagged_dup.file_edit.setText(str(dup_path))
    tagged_dup.extra_tags_edit.setText("long_hair")
    tagged_dup.dup_box.setChecked(True)
    tagged_dup._import()
    _pump(qapp)
    assert tagged_dup.result is not None
    assert tagged_dup.result.tagged_existing_count == 1
    assert "long_hair" in [t[3] for t in tags_for_image(dummy_bottle, image_id)]
    tagged_dup.close()
    _pump(qapp)

    keep = tmp_path / "keep_source.png"
    Image.new("RGB", (8, 8), (94, 95, 96)).save(keep)
    names_before = {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    }
    dlg_no = ImportDialog(dummy_bottle, user_id=1)
    dlg_no.file_edit.setText(str(keep))
    dlg_no.extra_tags_edit.setText("batchtag")
    dlg_no.delete_inputs_box.setChecked(True)
    dlg_no._import()
    _pump(qapp)
    assert questions and questions[-1][1] == QMessageBox.No
    assert keep.is_file()
    assert dlg_no.result is None
    assert dlg_no.status.text() == "Import cancelled."
    assert {
        row[0]
        for row in dummy_bottle.conn.execute("SELECT filename FROM images")
    } == names_before
    dlg_no.close()
    _pump(qapp)

    drop = tmp_path / "drop_source.png"
    Image.new("RGB", (8, 8), (97, 98, 99)).save(drop)
    dlg_yes = ImportDialog(dummy_bottle, user_id=1)
    dlg_yes.file_edit.setText(str(drop))
    dlg_yes.extra_tags_edit.setText("smile")
    dlg_yes.delete_inputs_box.setChecked(True)
    dlg_yes._import()
    _pump(qapp)
    assert not drop.exists()
    assert dlg_yes.result is not None
    drop_id = dlg_yes.result.added[0][1]
    assert [t[3] for t in tags_for_image(dummy_bottle, drop_id)] == ["smile"]
    assert "deleted 1 input file" in infos[-1]
    dlg_yes.close()
    _pump(qapp)


def test_filename_and_folder_modes_use_shared_extra_tags(
    qapp, dummy_bottle, tmp_path, monkeypatch
):
    from PyQt5.QtWidgets import QMessageBox

    from imgdb_app.gui import ImportDialog

    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok
    )
    named = tmp_path / "yande.re 21 solo heels.png"
    Image.new("RGB", (8, 8), (101, 102, 103)).save(named)
    dlg = ImportDialog(dummy_bottle, user_id=1)
    dlg.mode_filename.setChecked(True)
    dlg.filename_edit.setText(str(named))
    dlg._reload_filename_tags()
    by = {box.text(): box for box in dlg._filename_boxes}
    by["heels"].setChecked(False)
    dlg.extra_tags_edit.setText("batchtag")
    dlg._import()
    _pump(qapp)
    assert dlg.result is not None
    names = [t[3] for t in tags_for_image(dummy_bottle, dlg.result.added[0][1])]
    assert names == ["batchtag", "solo"]
    dlg.close()
    _pump(qapp)

    parent = tmp_path / "incoming"
    keep = parent / "first_sub" / "keep.png"
    keep.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (104, 105, 106)).save(keep)
    folder = ImportDialog(dummy_bottle, user_id=1)
    folder.mode_folder.setChecked(True)
    folder.folder_dlg.path_edit.setText(str(parent))
    folder.folder_dlg._reload_segments()
    folder.extra_tags_edit.setText("foldertag")
    folder._import()
    _pump(qapp)
    assert folder.result is not None
    folder_id = folder.result.added[0][1]
    folder_tags = [t[3] for t in tags_for_image(dummy_bottle, folder_id)]
    assert "foldertag" in folder_tags
    assert "first_sub" in folder_tags
    folder.close()
    _pump(qapp)
