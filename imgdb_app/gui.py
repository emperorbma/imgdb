"""Sign-on (pick bottle) + search grid + media pane."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import Qt, QSize, QUrl
from PyQt5.QtGui import QBrush, QColor, QIcon, QMovie, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .bottle import Bottle, discover_bottles, is_bottle
from .files import DuplicateHash, add_image, export_image, get_image, replace_image
from .search import save_image_tags, search_images, tags_for_image
from .thumbs import VIDEO, ensure_thumb

IMGDB_ROOT = Path("/home/emperorbma/imgdb")


class BottleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("imgdb — choose bottle")
        self.resize(420, 280)
        self.chosen: Path | None = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Sign on: pick a library (imgdb.ini + sqlite)."))
        self.list = QListWidget()
        for p in discover_bottles(IMGDB_ROOT):
            item = QListWidgetItem(p.name)
            item.setData(Qt.UserRole, str(p))
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(self._accept)
        layout.addWidget(self.list)
        row = QHBoxLayout()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        ok = QPushButton("Open")
        ok.clicked.connect(self._accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(browse)
        row.addStretch(1)
        row.addWidget(ok)
        row.addWidget(cancel)
        layout.addLayout(row)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Bottle directory", str(IMGDB_ROOT))
        if d:
            self.chosen = Path(d)
            self.accept()

    def _accept(self):
        item = self.list.currentItem()
        if item:
            self.chosen = Path(item.data(Qt.UserRole))
            self.accept()


class Viewer(QDialog):
    def __init__(self, bottle: Bottle, rec: dict, parent=None, on_tag_click=None):
        super().__init__(parent)
        self.bottle = bottle
        self.rec = rec
        self.on_tag_click = on_tag_click
        self.setWindowTitle(f"#{rec['image_id']} {rec['filename']}")
        self.resize(1000, 720)
        self._movie = None
        path = bottle.file_for(rec["hash"])
        ext = "." + str(rec["ext"]).lower().lstrip(".")

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.itemClicked.connect(self._tree_click)
        left_l.addWidget(self.tree, 1)
        self.tag_edit = QTextEdit()
        self.tag_edit.setMaximumHeight(70)
        self.tag_edit.setPlaceholderText("space-separated names (same as old memo)")
        left_l.addWidget(self.tag_edit)
        save = QPushButton("Save tags")
        save.clicked.connect(self._save_tags)
        left_l.addWidget(save)
        for caption, slot in (
            ("Add File", self._add_file),
            ("Replace File", self._replace_file),
            ("Save File", self._export_file),
        ):
            b = QPushButton(caption)
            b.clicked.connect(slot)
            left_l.addWidget(b)
        self.info = QLabel()
        self.info.setWordWrap(True)
        left_l.addWidget(self.info)
        split.addWidget(left)

        media = QWidget()
        media_l = QVBoxLayout(media)
        media_l.setContentsMargins(0, 0, 0, 0)
        if not path.is_file():
            media_l.addWidget(QLabel(f"Missing file: {path}"))
        elif ext in VIDEO:
            try:
                from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
                from PyQt5.QtMultimediaWidgets import QVideoWidget

                video = QVideoWidget()
                player = QMediaPlayer(self)
                player.setVideoOutput(video)
                player.setMedia(QMediaContent(QUrl.fromLocalFile(str(path))))
                player.play()
                self._player = player
                media_l.addWidget(video, 1)
            except Exception as exc:
                media_l.addWidget(QLabel(f"Video widget failed ({exc}).\n{path}"))
        elif ext == ".gif":
            lab = QLabel()
            lab.setAlignment(Qt.AlignCenter)
            movie = QMovie(str(path))
            lab.setMovie(movie)
            movie.start()
            self._movie = movie
            media_l.addWidget(lab, 1)
        else:
            lab = QLabel()
            lab.setAlignment(Qt.AlignCenter)
            pix = QPixmap(str(path))
            if pix.isNull():
                lab.setText(f"Could not load {path}")
            else:
                lab.setPixmap(
                    pix.scaled(820, 680, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
            media_l.addWidget(lab, 1)
        split.addWidget(media)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 780])

        layout = QVBoxLayout(self)
        layout.addWidget(split)
        self._fill_tags()
        self.info.setText(
            f"{rec.get('width')}x{rec.get('height')}  {rec.get('ext')}  "
            f"{rec.get('filesize')} bytes\n{path}"
        )

    def _fill_tags(self):
        self.tree.clear()
        rows = tags_for_image(self.bottle, self.rec["image_id"])
        groups: dict[str, QTreeWidgetItem] = {}
        names: list[str] = []
        for _cid, _sing, plural, name, color in rows:
            names.append(name)
            key = plural or "Tags"
            if key not in groups:
                head = QTreeWidgetItem([key])
                head.setForeground(0, QBrush(QColor(color)))
                head.setData(0, Qt.UserRole, None)
                self.tree.addTopLevelItem(head)
                groups[key] = head
            leaf = QTreeWidgetItem([name])
            leaf.setForeground(0, QBrush(QColor(color)))
            leaf.setData(0, Qt.UserRole, name)
            groups[key].addChild(leaf)
        self.tree.expandAll()
        self.tag_edit.setPlainText(" ".join(names))

    def _tree_click(self, item: QTreeWidgetItem, _col: int):
        name = item.data(0, Qt.UserRole)
        if name and self.on_tag_click:
            self.on_tag_click(name)
            self.accept()

    def _save_tags(self):
        try:
            save_image_tags(
                self.bottle, self.rec["image_id"], self.tag_edit.toPlainText()
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._fill_tags()

    def _add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add File")
        if not path:
            return
        try:
            new_id = add_image(self.bottle, Path(path))
        except DuplicateHash as dup:
            if (
                QMessageBox.question(
                    self,
                    "imgdb",
                    f"Hash already exists as image #{dup.image_id}. Open it?",
                )
                == QMessageBox.Yes
            ):
                rec = get_image(self.bottle, dup.image_id)
                if rec:
                    self.rec = rec
                    self.accept()
            return
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        rec = get_image(self.bottle, new_id)
        if rec:
            self.rec = rec
        QMessageBox.information(self, "imgdb", f"Added image #{new_id}")
        self.accept()

    def _replace_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Replace File")
        if not path:
            return
        try:
            replace_image(self.bottle, self.rec["image_id"], Path(path))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        rec = get_image(self.bottle, self.rec["image_id"])
        if rec:
            self.rec = rec
        QMessageBox.information(self, "imgdb", "Replaced file.")
        self.accept()

    def _export_file(self):
        ext = self.rec.get("ext") or "bin"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save File", self.rec.get("filename") or f"image.{ext}"
        )
        if not path:
            return
        try:
            written = export_image(self.bottle, self.rec["image_id"], Path(path))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        QMessageBox.information(self, "imgdb", f"Wrote {written}")


class Main(QMainWindow):
    def __init__(self, bottle: Bottle):
        super().__init__()
        self.bottle = bottle
        self.setWindowTitle(f"imgdb — {bottle.base.name}")
        self.resize(1100, 720)
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("tags (AND), empty = recent")
        self.search.returnPressed.connect(self.run_search)
        go = QPushButton("Search")
        go.clicked.connect(self.run_search)
        switch = QPushButton("Bottle…")
        switch.clicked.connect(self.switch_bottle)
        add = QPushButton("Add File")
        add.clicked.connect(self.add_file)
        row.addWidget(self.search, 1)
        row.addWidget(go)
        row.addWidget(add)
        row.addWidget(switch)
        v.addLayout(row)
        split = QSplitter(Qt.Horizontal)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(160, 160))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWordWrap(True)
        self.grid.itemDoubleClicked.connect(self.open_item)
        self.info = QTextEdit()
        self.info.setReadOnly(True)
        split.addWidget(self.grid)
        split.addWidget(self.info)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        self.status = QLabel()
        v.addWidget(self.status)
        self.run_search()

    def switch_bottle(self):
        dlg = BottleDialog(self)
        if dlg.exec_() != QDialog.Accepted or not dlg.chosen:
            return
        try:
            new = Bottle(dlg.chosen)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.bottle.close()
        self.bottle = new
        self.setWindowTitle(f"imgdb — {new.base.name}")
        self.run_search()

    def run_search(self):
        q = self.search.text()
        rows = search_images(self.bottle, q)
        self.grid.clear()
        for rec in rows[:80]:
            thumb = ensure_thumb(self.bottle, rec["hash"], rec["ext"])
            item = QListWidgetItem(f"#{rec['image_id']}\n{rec['filename']}")
            item.setData(Qt.UserRole, rec)
            if thumb:
                item.setIcon(QIcon(str(thumb)))
            self.grid.addItem(item)
        more = "" if len(rows) <= 80 else f" (showing 80 of {len(rows)})"
        self.status.setText(f"{len(rows)} hits{more} — {self.bottle.db_path}")
        self.info.setPlainText(
            f"bottle {self.bottle.base}\n"
            f"sqlite {self.bottle.db_path}\n"
            f"images {self.bottle.images_dir}\n"
        )

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add File")
        if not path:
            return
        try:
            new_id = add_image(self.bottle, Path(path))
        except DuplicateHash as dup:
            QMessageBox.information(
                self, "imgdb", f"Already in bottle as image #{dup.image_id}"
            )
            rec = get_image(self.bottle, dup.image_id)
            if rec:
                Viewer(self.bottle, rec, self).exec_()
            return
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.run_search()
        rec = get_image(self.bottle, new_id)
        if rec:
            Viewer(self.bottle, rec, self).exec_()

    def open_item(self, item: QListWidgetItem):
        rec = item.data(Qt.UserRole)

        def on_tag(name: str) -> None:
            self.search.setText(name)
            self.run_search()

        Viewer(self.bottle, rec, self, on_tag_click=on_tag).exec_()


def run_gui(base: Path | None) -> int:
    app = QApplication(sys.argv)
    bottle_path = base.resolve() if base is not None else None
    # ~/imgdb/imgdb.sh used to pass --base=. on the library root, which is not a bottle.
    if bottle_path is None or not is_bottle(bottle_path):
        dlg = BottleDialog()
        if dlg.exec_() != QDialog.Accepted or not dlg.chosen:
            return 0
        bottle_path = dlg.chosen
    try:
        bottle = Bottle(bottle_path)
    except Exception as exc:
        QMessageBox.critical(None, "imgdb", str(exc))
        return 1
    win = Main(bottle)
    win.show()
    return app.exec_()
