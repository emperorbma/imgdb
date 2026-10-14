"""Offscreen Qt checks for Image View first-open fit and Window layout."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PIL import Image

from imgdb_app.auth import User
from imgdb_app.files import add_image, get_image
from imgdb_app.gui import Main, Viewer
from imgdb_app.nav import first_image_id


@pytest.fixture(scope="module")
def qapp():
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _admin() -> User:
    return User(user_id=1, name="Admin", is_admin=True, show_ratings="N")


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
    assert win.viewer.rec is not None
    assert int(win.viewer.rec["image_id"]) == first_image_id(dummy_bottle)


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
