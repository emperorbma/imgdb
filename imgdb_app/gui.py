"""Sign-on (pick bottle) + search grid + media pane."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QBrush, QColor, QIcon, QKeySequence, QMovie, QPalette, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .admin import (
    add_rating,
    add_tag_category,
    backup_database,
    create_user,
    delete_alias,
    delete_rating,
    delete_tag,
    delete_tag_category,
    list_aliases,
    list_ratings_detail,
    list_tag_categories,
    list_tags,
    list_user_classes,
    list_users,
    parse_tag_count_filter,
    recount_tags,
    rename_tag,
    update_rating,
    update_tag,
    update_tag_category,
    update_user,
    upsert_alias,
)
from .auth import (
    User,
    format_show_ratings,
    list_ratings,
    login,
    effective_rating_id,
    parse_show_ratings,
    rating_allowed,
    save_show_ratings,
)
from .bottle import (
    Bottle,
    add_bottle_from_path,
    create_bottle,
    discover_bottles,
    is_bottle,
    library_root,
    rename_bottle,
    repair_bottles_under,
    set_library_root,
)
from .files import (
    DuplicateHash,
    export_image,
    export_suggested_name,
    export_suggested_path,
    file_md5,
    get_image,
    open_external,
    read_exif,
    replace_image,
    set_image_rating,
)
from .session_dirs import (
    remember_session_dir,
    remember_session_import,
    remember_session_transfer_dest,
    remember_session_transfer_options,
    session_browse_dir,
    session_import_prefs,
    session_transfer_dest,
    session_transfer_options,
)
from .filename_tags import (
    checked_filename_tags,
    parse_filename_tags,
    suggest_filename_checks,
)
from .import_folder import (
    IMPORT_EXTS,
    _parse_extra_tags,
    _with_extra_tags,
    delete_imported_inputs,
    import_folder,
    import_one_file,
    plan_import,
    segment_check_groups,
    successful_input_paths,
)
from .transfer import MissingTags, delete_image, plan_transfer, transfer_image
from .query import default_select_sql, list_tables, run_sql
from .nav import (
    PAGE_SIZE,
    clamp_page,
    first_image_id,
    last_image_id,
    next_image_id,
    page_count,
    page_slice,
    prev_image_id,
)
from .search import (
    SEARCH_HELP,
    existing_tag_colors,
    remove_tag_from_image,
    resolve_existing_tag_id,
    save_image_tags,
    search_images,
    tags_for_image,
)
from .thumbs import VIDEO, ensure_thumb

_ZOOM_STEP = 1.25
_ZOOM_MIN = 0.1
_ZOOM_MAX = 16.0


class BottleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("imgdb — choose bottle")
        self.resize(480, 320)
        self.chosen: Path | None = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Sign on: pick a library (imgdb.ini + sqlite)."))
        root_row = QHBoxLayout()
        self.root_label = QLabel()
        self.root_label.setWordWrap(True)
        root_row.addWidget(self.root_label, 1)
        change_root = QPushButton("Library root…")
        change_root.setToolTip(
            "Base directory for relative bottle names (saved in imgdb.master.ini)"
        )
        change_root.clicked.connect(self._change_root)
        root_row.addWidget(change_root)
        layout.addLayout(root_row)
        self.list = QListWidget()
        self._reload_list()
        self.list.itemDoubleClicked.connect(self._accept)
        layout.addWidget(self.list)
        row = QHBoxLayout()
        browse = QPushButton("Browse…")
        browse.setToolTip("Open a bottle directory once without registering it")
        browse.clicked.connect(self._browse)
        add_path = QPushButton("Add from path…")
        add_path.setToolTip("Register an existing bottle in imgdb.master.ini")
        add_path.clicked.connect(self._add_from_path)
        new_btn = QPushButton("New…")
        new_btn.clicked.connect(self._new_bottle)
        ok = QPushButton("Open")
        ok.clicked.connect(self._accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(browse)
        row.addWidget(add_path)
        row.addWidget(new_btn)
        row.addStretch(1)
        row.addWidget(ok)
        row.addWidget(cancel)
        layout.addLayout(row)

    def _reload_list(self, select: Path | None = None) -> None:
        root = library_root()
        self.root_label.setText(f"Library root: {root}")
        self.list.clear()
        select_row = 0
        for i, p in enumerate(discover_bottles(root)):
            item = QListWidgetItem(_bottle_label(p, root))
            item.setData(Qt.UserRole, str(p))
            item.setToolTip(str(p))
            self.list.addItem(item)
            if select is not None and p.resolve() == select.resolve():
                select_row = i
        if self.list.count():
            self.list.setCurrentRow(select_row)

    def _change_root(self) -> None:
        dlg = LibraryRootDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return
        self._reload_list()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(
            self, "Bottle directory", str(library_root())
        )
        if d:
            self.chosen = Path(d)
            self.accept()

    def _add_from_path(self):
        d = QFileDialog.getExistingDirectory(
            self, "Add bottle from path", str(library_root())
        )
        if not d:
            return
        try:
            path = add_bottle_from_path(Path(d))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._reload_list(select=path)
        self.chosen = path
        self.accept()

    def _new_bottle(self):
        dlg = NewBottleDialog(template=None, parent=self)
        if dlg.exec_() != QDialog.Accepted or dlg.created is None:
            return
        self.chosen = dlg.created.base
        dlg.created.close()
        self.accept()

    def _accept(self):
        item = self.list.currentItem()
        if item:
            self.chosen = Path(item.data(Qt.UserRole))
            self.accept()


def _bottle_label(path: Path, root: Path | None = None) -> str:
    root = (root or library_root()).resolve()
    try:
        rel = path.resolve().relative_to(root)
    except ValueError:
        return str(path)
    return rel.as_posix() if len(rel.parts) > 1 else path.name


class LibraryRootDialog(QDialog):
    """Set the configured base path for relative bottle names."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Library root")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Bottle names in imgdb.master.ini are relative to this directory.\n"
                "Absolute paths in the known list are unchanged."
            )
        )
        row = QHBoxLayout()
        self.path_edit = QLineEdit(str(library_root()))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Library root", self.path_edit.text() or str(library_root())
        )
        if d:
            self.path_edit.setText(d)

    def _ok(self) -> None:
        raw = self.path_edit.text().strip()
        if not raw:
            QMessageBox.warning(self, "imgdb", "Library root is required.")
            return
        try:
            set_library_root(Path(raw))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.accept()


class NewBottleDialog(QDialog):
    """Create an empty bottle under the library root."""

    def __init__(self, template: Bottle | None = None, parent=None):
        super().__init__(parent)
        self.template = template
        self.created: Bottle | None = None
        self.setWindowTitle("New bottle")
        layout = QVBoxLayout(self)
        root_row = QHBoxLayout()
        self.root_label = QLabel(f"Library root: {library_root()}")
        self.root_label.setWordWrap(True)
        root_row.addWidget(self.root_label, 1)
        change_root = QPushButton("Change…")
        change_root.clicked.connect(self._change_root)
        root_row.addWidget(change_root)
        layout.addLayout(root_row)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("directory name under library root")
        layout.addWidget(self.name_edit)
        self.copy_cats = QCheckBox("Copy tag categories and ratings from current bottle")
        if template is None:
            self.copy_cats.setEnabled(False)
            self.copy_cats.setChecked(False)
        else:
            self.copy_cats.setChecked(True)
            self.copy_cats.setText(
                f"Copy tag categories and ratings from {template.base.name}"
            )
        layout.addWidget(self.copy_cats)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name_edit.setFocus()

    def _change_root(self) -> None:
        dlg = LibraryRootDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return
        self.root_label.setText(f"Library root: {library_root()}")

    def _ok(self) -> None:
        name = self.name_edit.text().strip()
        template = self.template if self.copy_cats.isChecked() else None
        try:
            self.created = create_bottle(name, template=template)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.accept()


class RenameBottleDialog(QDialog):
    """Pick a bottle and a new directory name (rename runs in MainWindow)."""

    def __init__(self, current: Bottle | None = None, parent=None):
        super().__init__(parent)
        self.current = current
        self.selected: Path | None = None
        self.new_name = ""
        self.setWindowTitle("Rename bottle")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Rename a bottle folder. Mid-name dots are allowed; "
                "names may not start with a dot. Updates imgdb.master.ini "
                "when the bottle is prefer-listed."
            )
        )
        layout.addWidget(QLabel("Bottle"))
        self.bottle_combo = QComboBox()
        for path in discover_bottles():
            label = path.name
            if current is not None and path.resolve() == current.base.resolve():
                label = f"{path.name} (current)"
            self.bottle_combo.addItem(label, path)
        layout.addWidget(self.bottle_combo)
        layout.addWidget(QLabel("New name"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("new directory name")
        layout.addWidget(self.name_edit)
        if self.bottle_combo.count():
            self._fill_name(self.bottle_combo.currentIndex())
        self.bottle_combo.currentIndexChanged.connect(self._fill_name)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name_edit.setFocus()

    def _fill_name(self, index: int) -> None:
        path = self.bottle_combo.itemData(index)
        if isinstance(path, Path):
            self.name_edit.setText(path.name)

    def _ok(self) -> None:
        path = self.bottle_combo.currentData()
        new_name = self.name_edit.text().strip()
        if not isinstance(path, Path):
            QMessageBox.warning(self, "imgdb", "No bottle selected.")
            return
        if not new_name:
            QMessageBox.warning(self, "imgdb", "New name is required.")
            return
        self.selected = path
        self.new_name = new_name
        self.accept()


class LoginDialog(QDialog):
    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self.user: User | None = None
        self.setWindowTitle("imgdb — sign on")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Bottle: {bottle.base.name}"))
        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("username")
        self.user_edit.setText("Admin")
        self.pass_edit = QLineEdit()
        self.pass_edit.setPlaceholderText("password")
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.returnPressed.connect(self._ok)
        layout.addWidget(self.user_edit)
        layout.addWidget(self.pass_edit)
        row = QHBoxLayout()
        ok = QPushButton("OK")
        ok.clicked.connect(self._ok)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        layout.addLayout(row)
        self.user_edit.setFocus()

    def _ok(self):
        user = login(self.bottle, self.user_edit.text(), self.pass_edit.text())
        if user is None:
            QMessageBox.warning(self, "imgdb", "Login failed.")
            return
        self.user = user
        self.accept()


class VideoHost(QWidget):
    """Full-bleed QVideoWidget with a bottom overlay: pause, seek, volume."""

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
        from PyQt5.QtMultimediaWidgets import QVideoWidget

        self._seeking = False
        self.video = QVideoWidget(self)
        self.player = QMediaPlayer(self)
        self.player.setVideoOutput(self.video)
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(str(path))))
        self.player.setVolume(80)

        self.bar = QWidget(self)
        self.bar.setObjectName("videoOverlay")
        self.bar.setStyleSheet(
            "#videoOverlay {"
            "  background: rgba(0, 0, 0, 160);"
            "  color: #eee;"
            "}"
            "#videoOverlay QLabel { color: #eee; }"
            "#videoOverlay QPushButton {"
            "  background: transparent; color: #eee; border: none; padding: 2px 8px;"
            "}"
            "#videoOverlay QPushButton:hover { color: #fff; }"
            "#videoOverlay QSlider::groove:horizontal {"
            "  height: 4px; background: #555;"
            "}"
            "#videoOverlay QSlider::handle:horizontal {"
            "  width: 10px; margin: -5px 0; background: #ddd;"
            "}"
        )
        bar_l = QHBoxLayout(self.bar)
        bar_l.setContentsMargins(8, 4, 8, 4)
        bar_l.setSpacing(8)

        self.play_btn = QPushButton("Play")
        self.play_btn.setToolTip("Play / Pause (Space)")
        self.play_btn.clicked.connect(self.toggle_pause)
        bar_l.addWidget(self.play_btn)

        self.pos_label = QLabel("0:00")
        self.pos_label.setMinimumWidth(40)
        bar_l.addWidget(self.pos_label)

        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.setToolTip("Seek")
        self.seek.sliderPressed.connect(self._seek_pressed)
        self.seek.sliderReleased.connect(self._seek_released)
        self.seek.sliderMoved.connect(self._seek_moved)
        bar_l.addWidget(self.seek, 1)

        self.dur_label = QLabel("0:00")
        self.dur_label.setMinimumWidth(40)
        bar_l.addWidget(self.dur_label)

        self.mute_btn = QPushButton("Vol")
        self.mute_btn.setToolTip("Mute / unmute")
        self.mute_btn.clicked.connect(self._toggle_mute)
        bar_l.addWidget(self.mute_btn)

        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(90)
        self.volume.setToolTip("Volume")
        self.volume.valueChanged.connect(self._volume_changed)
        bar_l.addWidget(self.volume)

        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.stateChanged.connect(self._state_changed)
        # Wait for Play / Space — do not autoplay video (gifs still autoplay).
        self.setMinimumHeight(120)
        self.setFocusPolicy(Qt.StrongFocus)

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        secs = max(0, int(ms) // 1000)
        m, s = divmod(secs, 60)
        h, m = divmod(m, 60)
        if h:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m}:{s:02d}"

    def toggle_pause(self) -> None:
        from PyQt5.QtMultimedia import QMediaPlayer

        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop(self) -> None:
        self.player.stop()

    def _state_changed(self, state) -> None:
        from PyQt5.QtMultimedia import QMediaPlayer

        playing = state == QMediaPlayer.PlayingState
        self.play_btn.setText("Pause" if playing else "Play")

    def _duration_changed(self, duration: int) -> None:
        self.seek.setRange(0, max(0, int(duration)))
        self.dur_label.setText(self._fmt_ms(duration))

    def _position_changed(self, position: int) -> None:
        if not self._seeking:
            self.seek.setValue(int(position))
        self.pos_label.setText(self._fmt_ms(position))

    def _seek_pressed(self) -> None:
        self._seeking = True

    def _seek_moved(self, position: int) -> None:
        self.pos_label.setText(self._fmt_ms(position))

    def _seek_released(self) -> None:
        self.player.setPosition(int(self.seek.value()))
        self._seeking = False

    def _volume_changed(self, value: int) -> None:
        self.player.setVolume(int(value))
        if value > 0 and self.player.isMuted():
            self.player.setMuted(False)
            self.mute_btn.setText("Vol")

    def _toggle_mute(self) -> None:
        muted = not self.player.isMuted()
        self.player.setMuted(muted)
        self.mute_btn.setText("Muted" if muted else "Vol")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.video.setGeometry(self.rect())
        bar_h = max(self.bar.sizeHint().height(), 36)
        self.bar.setGeometry(0, max(0, self.height() - bar_h), self.width(), bar_h)
        self.bar.raise_()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            self.toggle_pause()
            event.accept()
            return
        super().keyPressEvent(event)


class ExifDialog(QDialog):
    """Read-only EXIF table for one media file."""

    def __init__(self, path: Path, rows: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"EXIF — {path.name}")
        self.resize(560, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(str(path)))
        table = QTableWidget(len(rows), 2)
        table.setHorizontalHeaderLabels(["Tag", "Value"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for r, (name, value) in enumerate(rows):
            table.setItem(r, 0, QTableWidgetItem(name))
            table.setItem(r, 1, QTableWidgetItem(value))
        layout.addWidget(table, 1)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        close.accepted.connect(self.accept)
        layout.addWidget(close)


class Viewer(QWidget):
    def __init__(
        self,
        bottle: Bottle,
        rec: dict | None,
        parent=None,
        on_tag_click=None,
        on_search=None,
        user_id: int = 2,
        on_changed=None,
        show_ratings: str = "",
        is_admin: bool = False,
        id_nav_visible: bool | None = None,
        catalog_visible: bool | None = None,  # alias for id_nav_visible
    ):
        super().__init__(parent)
        self.bottle = bottle
        self.rec = rec
        self.on_tag_click = on_tag_click
        self.on_search = on_search
        self.on_changed = on_changed
        self.user_id = user_id
        self.show_ratings = show_ratings
        self.is_admin = is_admin
        self._filling_rating = False
        self._movie = None
        self._player = None
        self._full_pix: QPixmap | None = None
        self._pix_lab: QLabel | None = None
        self._scroll: QScrollArea | None = None
        self._fit_pending = False
        self._zoom = 1.0
        self._exif_rows: list[tuple[str, str]] = []
        self._exif_path: Path | None = None
        self._on_id_nav_toggled = None
        self.setFocusPolicy(Qt.StrongFocus)

        self.split = QSplitter(Qt.Horizontal)

        # Tags stay available for everyone; ID navigation is optional.
        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tag_context_menu)
        self.tree.itemClicked.connect(self._tree_click)
        left_l.addWidget(self.tree, 1)
        self.tag_edit = QTextEdit()
        self.tag_edit.setMaximumHeight(70)
        self.tag_edit.setPlaceholderText("space-separated names (same as old memo)")
        left_l.addWidget(self.tag_edit)
        save = QPushButton("Save tags")
        save.clicked.connect(self._save_tags)
        left_l.addWidget(save)

        self.id_nav = QWidget()
        id_l = QVBoxLayout(self.id_nav)
        id_l.setContentsMargins(0, 0, 0, 0)
        goto_row = QHBoxLayout()
        self.goto_edit = QLineEdit()
        self.goto_edit.setPlaceholderText("id")
        self.goto_edit.setToolTip("Go to image id (Ctrl+G)")
        self.goto_edit.returnPressed.connect(self._goto_id)
        goto_btn = QPushButton("Go to")
        goto_btn.setToolTip("Go to image id (Ctrl+G)")
        goto_btn.clicked.connect(self._goto_id)
        goto_row.addWidget(self.goto_edit)
        goto_row.addWidget(goto_btn)
        id_l.addLayout(goto_row)
        nav = QHBoxLayout()
        for cap, slot, tip in (
            ("First", self._first, "First image (Home)"),
            ("Prior", self._prior, "Prior image (Left)"),
            ("Next", self._next, "Next image (Right)"),
            ("Last", self._last, "Last image (End)"),
        ):
            b = QPushButton(cap)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            nav.addWidget(b)
        id_l.addLayout(nav)
        left_l.addWidget(self.id_nav)
        self.split.addWidget(left)

        # Always-visible tools beside the media pane.
        tools = QWidget()
        tools_l = QVBoxLayout(tools)
        tools_l.setContentsMargins(0, 0, 0, 0)
        for caption, slot in (
            ("Add File", self._add_file),
            ("Replace File", self._replace_file),
            ("Save File", self._export_file),
            ("Transfer…", self._transfer_file),
            ("Open File", self._open_file),
            ("Delete", self._delete_image),
        ):
            b = QPushButton(caption)
            b.clicked.connect(slot)
            tools_l.addWidget(b)
        self.actual = QCheckBox("Actual size")
        self.actual.setChecked(False)
        self.actual.setToolTip(
            "Show one image pixel per screen pixel (100% of native). "
            "Off uses fit-to-pane as the 100% zoom baseline."
        )
        self.actual.toggled.connect(self._actual_toggled)
        tools_l.addWidget(self.actual)
        zoom_row = QHBoxLayout()
        zoom_out = QPushButton("−")
        zoom_out.setFixedWidth(32)
        zoom_out.setToolTip("Zoom out (Ctrl+-)")
        zoom_out.clicked.connect(self._zoom_out)
        zoom_in = QPushButton("+")
        zoom_in.setFixedWidth(32)
        zoom_in.setToolTip("Zoom in (Ctrl++)")
        zoom_in.clicked.connect(self._zoom_in)
        fit_btn = QPushButton("Fit")
        fit_btn.setToolTip("Fit to pane (Ctrl+0)")
        fit_btn.clicked.connect(self._zoom_fit)
        self.zoom_label = QLabel()
        self.zoom_label.setMinimumWidth(48)
        self._update_zoom_label()
        zoom_row.addWidget(zoom_out)
        zoom_row.addWidget(zoom_in)
        zoom_row.addWidget(fit_btn)
        zoom_row.addWidget(self.zoom_label)
        zoom_row.addStretch(1)
        tools_l.addLayout(zoom_row)
        self.rating = QComboBox()
        self.rating.currentIndexChanged.connect(self._rating_changed)
        tools_l.addWidget(self.rating)
        self._reload_ratings()
        self.exif_btn = QPushButton("EXIF…")
        self.exif_btn.setToolTip("Show EXIF metadata when the file has any")
        self.exif_btn.clicked.connect(self._show_exif)
        tools_l.addWidget(self.exif_btn)
        self.info = QLabel()
        self.info.setWordWrap(True)
        tools_l.addWidget(self.info)
        tools_l.addStretch(1)
        tools.setMaximumWidth(180)
        tools.setMinimumWidth(140)

        self.media = QWidget()
        self.media_l = QVBoxLayout(self.media)
        self.media_l.setContentsMargins(0, 0, 0, 0)

        right = QWidget()
        right_l = QHBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.setSpacing(6)
        right_l.addWidget(tools)
        right_l.addWidget(self.media, 1)
        self.split.addWidget(right)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([220, 780])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.split)
        self._install_shortcuts()
        if id_nav_visible is None:
            id_nav_visible = catalog_visible
        show_id_nav = is_admin if id_nav_visible is None else id_nav_visible
        self.set_id_nav_visible(show_id_nav)
        self._show_rec(rec)

    def id_nav_visible(self) -> bool:
        # Prefer isHidden(): isVisible() is False until the window is shown.
        return not self.id_nav.isHidden()

    # Back-compat aliases used by older call sites / tests.
    def catalog_visible(self) -> bool:
        return self.id_nav_visible()

    def set_id_nav_visible(self, visible: bool) -> None:
        visible = bool(visible)
        if self.id_nav_visible() == visible:
            return
        self.id_nav.setVisible(visible)
        if self._on_id_nav_toggled is not None:
            self._on_id_nav_toggled(visible)

    def set_catalog_visible(self, visible: bool) -> None:
        self.set_id_nav_visible(visible)

    def _typing(self) -> bool:
        w = QApplication.focusWidget()
        return isinstance(w, (QLineEdit, QTextEdit))

    def _bind_shortcut(self, key, slot, *, when_typing: bool = False) -> QShortcut:
        sc = QShortcut(QKeySequence(key), self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)

        def _run(s=slot, allow_typing=when_typing):
            if not allow_typing and self._typing():
                return
            s()

        sc.activated.connect(_run)
        self._shortcuts.append(sc)
        return sc

    def _install_shortcuts(self) -> None:
        # Image-viewer nav: works while focus is on the tree, media pane, etc.
        self._shortcuts: list[QShortcut] = []
        self._bind_shortcut(Qt.Key_Left, self._prior)
        self._bind_shortcut(Qt.Key_Right, self._next)
        self._bind_shortcut(Qt.Key_Home, self._first)
        self._bind_shortcut(Qt.Key_End, self._last)
        self._bind_shortcut("Ctrl+G", self._focus_goto, when_typing=True)
        if self.on_search is not None:
            self._bind_shortcut("Ctrl+F", self.on_search, when_typing=True)
        # Explicit chords (QKeySequence.ZoomIn/Out can be empty on some platforms).
        self._bind_shortcut("Ctrl+=", self._zoom_in)
        self._bind_shortcut("Ctrl++", self._zoom_in)
        self._bind_shortcut("Ctrl+-", self._zoom_out)
        self._bind_shortcut("Ctrl+0", self._zoom_fit)
        self._bind_shortcut(Qt.Key_Space, self._toggle_video_pause)

    def _focus_goto(self) -> None:
        if not self.id_nav_visible():
            self.set_id_nav_visible(True)
        self.goto_edit.setFocus()
        self.goto_edit.selectAll()

    def _show_exif(self) -> None:
        if not self._exif_rows or self._exif_path is None:
            QMessageBox.information(self, "imgdb", "No EXIF metadata in this file.")
            return
        ExifDialog(self._exif_path, self._exif_rows, self).exec_()

    def _update_zoom_label(self) -> None:
        self.zoom_label.setText(f"{int(round(self._zoom * 100))}%")

    def _set_zoom(self, zoom: float) -> None:
        self._zoom = max(_ZOOM_MIN, min(_ZOOM_MAX, float(zoom)))
        self._update_zoom_label()
        self._apply_fit()

    def _zoom_in(self) -> None:
        self._set_zoom(self._zoom * _ZOOM_STEP)

    def _zoom_out(self) -> None:
        self._set_zoom(self._zoom / _ZOOM_STEP)

    def _zoom_fit(self) -> None:
        self.actual.blockSignals(True)
        self.actual.setChecked(False)
        self.actual.blockSignals(False)
        self._set_zoom(1.0)

    def _actual_toggled(self, *_args) -> None:
        # Actual size is native 100%; keep the zoom multiplier as-is.
        self._apply_fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_fit()

    def eventFilter(self, obj, event):
        if self._scroll is not None and obj is self._scroll.viewport():
            if event.type() == QEvent.Resize:
                self._apply_fit()
            elif (
                event.type() == QEvent.Wheel
                and event.modifiers() & Qt.ControlModifier
            ):
                if event.angleDelta().y() > 0:
                    self._zoom_in()
                elif event.angleDelta().y() < 0:
                    self._zoom_out()
                return True
        return super().eventFilter(obj, event)

    def _schedule_fit(self):
        if self._fit_pending:
            return
        self._fit_pending = True
        QTimer.singleShot(0, self._run_scheduled_fit)

    def _run_scheduled_fit(self):
        self._fit_pending = False
        self._apply_fit()

    def _fit_area(self) -> tuple[int, int]:
        if self._scroll is not None:
            vp = self._scroll.viewport()
            return max(vp.width(), 1), max(vp.height(), 1)
        return max(self.media.width(), 1), max(self.media.height(), 1)

    def _clear_media(self):
        if self._player is not None:
            self._player.stop()
            self._player = None
        self._movie = None
        self._full_pix = None
        self._pix_lab = None
        self._scroll = None
        while self.media_l.count():
            item = self.media_l.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _toggle_video_pause(self) -> None:
        if isinstance(self._player, VideoHost):
            self._player.toggle_pause()

    def _show_rec(self, rec: dict | None) -> None:
        self.rec = rec
        self._zoom = 1.0
        self._update_zoom_label()
        self._clear_media()
        self._exif_rows = []
        self._exif_path = None
        self.exif_btn.setEnabled(False)
        self.exif_btn.setText("EXIF…")
        if rec is None:
            self.goto_edit.clear()
            self.tree.clear()
            self.tag_edit.clear()
            self.info.setText("No images in this bottle.")
            self.media_l.addWidget(QLabel("No images in this bottle."))
            return
        self.goto_edit.setText(str(rec["image_id"]))
        self._sync_rating_combo(rec.get("rating_id"))
        self._fill_tags()
        path = self.bottle.file_for(rec["hash"])
        ext = "." + str(rec["ext"]).lower().lstrip(".")
        # Prefer catalog original name (same idea as Search grid labels).
        display_name = export_suggested_name(rec)
        info_lines = [
            f"#{rec.get('image_id')}  {display_name}",
            f"{rec.get('width')}x{rec.get('height')}  {rec.get('ext')}  "
            f"{rec.get('filesize')} bytes",
            f"hash {rec.get('hash')}",
            f"stored {path}",
        ]
        if path.is_file():
            self._exif_path = path
            self._exif_rows = read_exif(path)
            if self._exif_rows:
                self.exif_btn.setEnabled(True)
                self.exif_btn.setText(f"EXIF ({len(self._exif_rows)})…")
                info_lines.append(f"EXIF: {len(self._exif_rows)} tags")
            else:
                info_lines.append("EXIF: none")
        self.info.setText("\n".join(info_lines))
        if not path.is_file():
            self.media_l.addWidget(QLabel(f"Missing file: {path}"))
            return
        if ext in VIDEO:
            try:
                host = VideoHost(path, self)
                self._player = host
                self.media_l.addWidget(host, 1)
            except Exception as exc:
                self.media_l.addWidget(QLabel(f"Video widget failed ({exc}).\n{path}"))
            return
        if ext == ".gif":
            lab = QLabel()
            movie = QMovie(str(path))
            self._movie = movie
            self._pix_lab = lab
            lab.setMovie(movie)

            def _movie_ready(_frame=0, movie=movie):
                try:
                    movie.frameChanged.disconnect(_movie_ready)
                except TypeError:
                    pass
                self._schedule_fit()

            movie.frameChanged.connect(_movie_ready)
            movie.start()
            self._mount_scroll(lab)
            self._schedule_fit()
            return
        pix = QPixmap(str(path))
        lab = QLabel()
        if pix.isNull():
            lab.setText(f"Could not load {path}")
            lab.setAlignment(Qt.AlignCenter)
            self.media_l.addWidget(lab, 1)
            return
        self._full_pix = pix
        self._pix_lab = lab
        self._mount_scroll(lab)
        self._schedule_fit()

    def _mount_scroll(self, lab: QLabel) -> None:
        lab.setAlignment(Qt.AlignCenter)
        lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        lab.setMinimumSize(0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignCenter)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(lab)
        scroll.viewport().installEventFilter(self)
        self._scroll = scroll
        self.media_l.addWidget(scroll, 1)

    def _use_scrollbars(self, on: bool) -> None:
        if self._scroll is None:
            return
        policy = Qt.ScrollBarAsNeeded if on else Qt.ScrollBarAlwaysOff
        self._scroll.setWidgetResizable(not on)
        self._scroll.setHorizontalScrollBarPolicy(policy)
        self._scroll.setVerticalScrollBarPolicy(policy)

    def _release_label(self) -> None:
        lab = self._pix_lab
        if lab is None:
            return
        lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        lab.setMinimumSize(0, 0)
        lab.setMaximumSize(16777215, 16777215)

    def _display_size(self, native_w: int, native_h: int) -> QSize | None:
        """Pixel size to draw: fit or native baseline, times zoom."""
        if native_w < 1 or native_h < 1:
            return None
        if self.actual.isChecked():
            tw, th = native_w, native_h
        else:
            vw, vh = self._fit_area()
            if vw < 32 or vh < 32:
                return None
            fitted = QSize(native_w, native_h).scaled(vw, vh, Qt.KeepAspectRatio)
            tw, th = fitted.width(), fitted.height()
        tw = max(1, int(round(tw * self._zoom)))
        th = max(1, int(round(th * self._zoom)))
        return QSize(tw, th)

    def _apply_fit(self, *_args):
        if self._movie is not None:
            self._apply_movie()
            return
        pix = self._full_pix
        lab = self._pix_lab
        if pix is None or lab is None:
            return
        size = self._display_size(pix.width(), pix.height())
        if size is None:
            if self.isVisible():
                self._schedule_fit()
            return
        if size == pix.size():
            shown = pix
        else:
            shown = pix.scaled(
                size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
        lab.setPixmap(shown)
        if self._needs_scrollbars(size):
            self._use_scrollbars(True)
            lab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            lab.setFixedSize(size)
            return
        self._use_scrollbars(False)
        self._release_label()

    def _needs_scrollbars(self, size: QSize) -> bool:
        """Scroll when the drawn image is larger than the viewport."""
        vw, vh = self._fit_area()
        return size.width() > vw + 1 or size.height() > vh + 1

    def _apply_movie(self) -> None:
        movie = self._movie
        lab = self._pix_lab
        if movie is None:
            return
        frame = movie.frameRect()
        if frame.width() < 1 or frame.height() < 1:
            return
        size = self._display_size(frame.width(), frame.height())
        if size is None:
            if self.isVisible():
                self._schedule_fit()
            return
        movie.setScaledSize(size)
        if self._needs_scrollbars(size):
            self._use_scrollbars(True)
            if lab is not None:
                lab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                lab.setFixedSize(size)
            return
        self._use_scrollbars(False)
        self._release_label()

    def _reload_ratings(self) -> None:
        self._filling_rating = True
        self.rating.clear()
        rows = list_ratings(self.bottle)
        self.rating.setVisible(bool(rows))
        for rid, label in rows:
            self.rating.addItem(label, rid)
        self._filling_rating = False
        if self.rec is not None:
            self._sync_rating_combo(self.rec.get("rating_id"))

    def _sync_rating_combo(self, rating_id) -> None:
        self._filling_rating = True
        idx = self.rating.findData(effective_rating_id(rating_id))
        self.rating.setCurrentIndex(idx)
        self._filling_rating = False

    def _rating_changed(self) -> None:
        if self._filling_rating or self.rec is None:
            return
        rid = self.rating.currentData()
        if rid is None:
            return
        set_image_rating(self.bottle, int(self.rec["image_id"]), int(rid))
        self.rec["rating_id"] = int(rid)
        if self.on_changed:
            self.on_changed()
        if not rating_allowed(self.show_ratings, int(rid)):
            self._next()

    def _show_visible(self, rec: dict | None) -> None:
        if rec is None:
            return
        if not rating_allowed(self.show_ratings, rec.get("rating_id")):
            QMessageBox.warning(self, "imgdb", "That image is outside your visible ratings.")
            return
        self._show_rec(rec)

    def _goto_id(self):
        try:
            iid = int(self.goto_edit.text().strip())
        except ValueError:
            return
        rec = get_image(self.bottle, iid)
        if rec is None:
            QMessageBox.warning(self, "imgdb", f"No image #{iid}")
            return
        self._show_visible(rec)

    def _first(self):
        iid = first_image_id(self.bottle, self.show_ratings)
        if iid is not None:
            rec = get_image(self.bottle, iid)
            if rec:
                self._show_rec(rec)

    def _last(self):
        iid = last_image_id(self.bottle, self.show_ratings)
        if iid is not None:
            rec = get_image(self.bottle, iid)
            if rec:
                self._show_rec(rec)

    def _next(self):
        if self.rec is None:
            self._first()
            return
        iid = next_image_id(self.bottle, int(self.rec["image_id"]), self.show_ratings)
        if iid is None:
            # Already on the last visible image — stay put (do not clear to empty).
            return
        rec = get_image(self.bottle, iid)
        if rec:
            self._show_rec(rec)

    def _prior(self):
        if self.rec is None:
            self._last()
            return
        iid = prev_image_id(self.bottle, int(self.rec["image_id"]), self.show_ratings)
        if iid is None:
            # Already on the first visible image — stay put.
            return
        rec = get_image(self.bottle, iid)
        if rec:
            self._show_rec(rec)

    def _open_file(self):
        if self.rec is None:
            return
        path = self.bottle.file_for(self.rec["hash"])
        try:
            open_external(path)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))

    def _delete_image(self) -> None:
        """Confirm, then drop only the current image from this bottle."""
        if self.rec is None:
            return
        iid = int(self.rec["image_id"])
        name = export_suggested_name(self.rec)
        answer = QMessageBox.question(
            self,
            "imgdb",
            (
                f"Delete image #{iid} {name!r}?\n"
                "This removes the image file, the image row, and its tag links."
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            delete_image(self.bottle, iid)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        nxt = next_image_id(self.bottle, iid, self.show_ratings)
        if nxt is None:
            nxt = prev_image_id(self.bottle, iid, self.show_ratings)
        rec = get_image(self.bottle, nxt) if nxt is not None else None
        if rec is not None:
            self._show_visible(rec)
        else:
            self._show_rec(None)
        if self.on_changed:
            self.on_changed()

    def _fill_tags(self):
        self.tree.clear()
        if self.rec is None:
            self.tag_edit.clear()
            return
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

    def _tag_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        name = item.data(0, Qt.UserRole)
        if not name:
            return
        menu = QMenu(self)
        search_act = menu.addAction("Search tag")
        copy_act = menu.addAction("Copy tag name")
        remove_act = menu.addAction("Remove from image")
        rename_act = None
        cat_menu = None
        if self.is_admin:
            menu.addSeparator()
            rename_act = menu.addAction("Rename tag…")
            cat_menu = menu.addMenu("Set category")
            none_act = cat_menu.addAction("(none)")
            none_act.setData(0)
            for cat in list_tag_categories(self.bottle):
                act = cat_menu.addAction(cat["name"])
                act.setData(int(cat["category_id"]))
        chosen = menu.exec_(self.tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is search_act:
            if self.on_tag_click:
                self.on_tag_click(str(name))
            return
        if chosen is copy_act:
            QApplication.clipboard().setText(str(name))
            return
        if chosen is remove_act:
            self._ctx_remove_tag(str(name))
            return
        if rename_act is not None and chosen is rename_act:
            self._ctx_rename_tag(str(name))
            return
        if cat_menu is not None and chosen.parent() is cat_menu:
            cat_id = chosen.data()
            if cat_id is not None:
                self._ctx_set_tag_category(str(name), int(cat_id))

    def _ctx_remove_tag(self, name: str) -> None:
        if self.rec is None:
            return
        try:
            remove_tag_from_image(self.bottle, int(self.rec["image_id"]), name)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._fill_tags()
        if self.on_changed:
            self.on_changed()

    def _ctx_rename_tag(self, name: str) -> None:
        new, ok = QInputDialog.getText(
            self, "Rename tag", f"Rename {name!r} to:", text=name
        )
        if not ok:
            return
        try:
            result = rename_tag(self.bottle, name, new)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._fill_tags()
        if self.on_changed:
            self.on_changed()
        if result["merged"]:
            self.info.setText(
                f"Merged {result['old_name']!r} into {result['new_name']!r}.\n"
                + self.info.text()
            )

    def _ctx_set_tag_category(self, name: str, category_id: int) -> None:
        tid = resolve_existing_tag_id(self.bottle, name)
        if tid is None:
            QMessageBox.warning(self, "imgdb", f"tag {name!r} not found")
            return
        try:
            update_tag(self.bottle, tid, category_id=int(category_id))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._fill_tags()
        if self.on_changed:
            self.on_changed()

    def _save_tags(self):
        if self.rec is None:
            return
        try:
            save_image_tags(
                self.bottle, self.rec["image_id"], self.tag_edit.toPlainText()
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._fill_tags()

    def _add_file(self):
        dlg = ImportDialog(self.bottle, user_id=self.user_id, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        result = dlg.result
        rec = None
        if result is not None and result.added:
            rec = get_image(self.bottle, result.added[-1][1])
        elif result is not None and result.skipped_dup:
            rec = get_image(self.bottle, result.skipped_dup[0][1])
        if rec:
            self._show_rec(rec)
        if self.on_changed:
            self.on_changed()

    def _replace_file(self):
        if self.rec is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Replace File", str(session_browse_dir())
        )
        if not path:
            return
        remember_session_dir(path)
        try:
            replace_image(
                self.bottle, self.rec["image_id"], Path(path), user_id=self.user_id
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        rec = get_image(self.bottle, self.rec["image_id"])
        if rec:
            self._show_rec(rec)
        QMessageBox.information(self, "imgdb", "Replaced file.")
        if self.on_changed:
            self.on_changed()

    def _export_file(self):
        if self.rec is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save File", str(export_suggested_path(self.rec))
        )
        if not path:
            return
        remember_session_dir(path)
        try:
            written = export_image(self.bottle, self.rec["image_id"], Path(path))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        QMessageBox.information(self, "imgdb", f"Wrote {written}")

    def _transfer_file(self):
        if self.rec is None:
            return
        dlg = TransferDialog(self.bottle, self.rec["image_id"], self)
        if dlg.exec_() != QDialog.Accepted or dlg.result is None:
            return
        result = dlg.result
        msg = f"Transferred as image #{result.dest_image_id} in {dlg.dest_bottle.base.name}."
        if result.created_tags:
            msg += "\nCreated tags: " + ", ".join(result.created_tags)
        if result.created_categories:
            msg += "\nCreated categories: " + ", ".join(result.created_categories)
        if result.deleted_source:
            msg += "\nRemoved from this bottle."
            nxt = next_image_id(
                self.bottle, self.rec["image_id"], self.show_ratings
            )
            if nxt is None:
                nxt = prev_image_id(
                    self.bottle, self.rec["image_id"], self.show_ratings
                )
            if nxt is not None:
                self._show_visible(get_image(self.bottle, nxt))
            else:
                self._show_rec(None)
        QMessageBox.information(self, "imgdb", msg)
        if self.on_changed:
            self.on_changed()


class TransferDialog(QDialog):
    """Pick a destination bottle; copy or move with tag checks."""

    def __init__(self, source: Bottle, image_id: int, parent=None):
        super().__init__(parent)
        self.source = source
        self.image_id = image_id
        self.dest_bottle: Bottle | None = None
        self.result = None
        self.setWindowTitle("Transfer to bottle")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Image #{image_id} → choose destination"))
        dest_row = QHBoxLayout()
        self.combo = QComboBox()
        self._dests: list[Bottle] = []
        dest_row.addWidget(self.combo, 1)
        add_path = QPushButton("Add from path…")
        add_path.clicked.connect(self._add_from_path)
        dest_row.addWidget(add_path)
        new_btn = QPushButton("New…")
        new_btn.clicked.connect(self._new_bottle)
        dest_row.addWidget(new_btn)
        layout.addLayout(dest_row)
        self._reload_dests()
        delete_on, generate_on = session_transfer_options()
        self.delete_box = QCheckBox("Delete from current bottle after transfer")
        self.delete_box.setChecked(delete_on)
        layout.addWidget(self.delete_box)
        self.generate_box = QCheckBox(
            "Create missing tags (and categories) on destination"
        )
        self.generate_box.setChecked(generate_on)
        layout.addWidget(self.generate_box)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        self.ok_btn = buttons.button(QDialogButtonBox.Ok)
        layout.addWidget(buttons)
        self.combo.currentIndexChanged.connect(self._refresh_plan)
        self.generate_box.toggled.connect(self._refresh_plan)
        self._refresh_plan()

    def _reload_dests(self, select: Path | None = None) -> None:
        keep_select = select.resolve() if select is not None else None
        current_path = None
        cur = self._current_dest()
        if cur is not None and keep_select is None:
            current_path = cur.base.resolve()
        remembered = session_transfer_dest()
        for b in self._dests:
            try:
                b.close()
            except Exception:
                pass
        self._dests.clear()
        self.combo.blockSignals(True)
        self.combo.clear()
        src_base = self.source.base.resolve()
        select_index = -1
        root = library_root()
        for path in discover_bottles():
            resolved = path.resolve()
            if resolved == src_base:
                continue
            try:
                b = Bottle(path)
            except Exception:
                continue
            self._dests.append(b)
            self.combo.addItem(_bottle_label(path, root), path)
            # Prefer explicit select, then current combo, then session last dest.
            target = keep_select or current_path or remembered
            if target is not None and resolved == target.resolve():
                select_index = self.combo.count() - 1
        if select_index >= 0:
            self.combo.setCurrentIndex(select_index)
        elif self.combo.count():
            self.combo.setCurrentIndex(0)
        self.combo.blockSignals(False)

    def _add_from_path(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Add bottle from path", str(library_root())
        )
        if not d:
            return
        try:
            path = add_bottle_from_path(Path(d))
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        if path.resolve() == self.source.base.resolve():
            QMessageBox.warning(self, "imgdb", "That is the current bottle.")
            return
        self._reload_dests(select=path)
        self._refresh_plan()

    def _new_bottle(self) -> None:
        dlg = NewBottleDialog(template=self.source, parent=self)
        if dlg.exec_() != QDialog.Accepted or dlg.created is None:
            return
        created_path = dlg.created.base
        dlg.created.close()
        # New empty bottles usually need generate_tags for the first transfer.
        self.generate_box.setChecked(True)
        self._reload_dests(select=created_path)
        self._refresh_plan()

    def _current_dest(self) -> Bottle | None:
        idx = self.combo.currentIndex()
        if idx < 0 or idx >= len(self._dests):
            return None
        return self._dests[idx]

    def _refresh_plan(self) -> None:
        dest = self._current_dest()
        if dest is None:
            self.status.setText("No other bottles found. Use New… to create one.")
            self.ok_btn.setEnabled(False)
            return
        try:
            plan = plan_transfer(self.source, dest, self.image_id)
        except Exception as exc:
            self.status.setText(str(exc))
            self.ok_btn.setEnabled(False)
            return
        lines = [f"Tags on image: {', '.join(plan.tag_names) or '(none)'}"]
        if plan.dest_duplicate_id is not None:
            lines.append(
                f"Hash already exists on destination as image #{plan.dest_duplicate_id}."
            )
            self.status.setText("\n".join(lines))
            self.ok_btn.setEnabled(False)
            return
        if plan.missing:
            lines.append("Missing on destination: " + ", ".join(plan.missing))
            if self.generate_box.isChecked():
                lines.append("Those tags will be created.")
                self.ok_btn.setEnabled(True)
            else:
                lines.append(
                    "Enable “Create missing tags (and categories)” "
                    "or add them on the destination first."
                )
                self.ok_btn.setEnabled(False)
        else:
            lines.append("All tags resolve on the destination.")
            self.ok_btn.setEnabled(True)
        self.status.setText("\n".join(lines))

    def _close_dests(self) -> None:
        for b in self._dests:
            try:
                b.close()
            except Exception:
                pass
        self._dests.clear()

    def _ok(self) -> None:
        dest = self._current_dest()
        if dest is None:
            return
        parent = self.parent()
        user_id = getattr(parent, "user_id", 2) if parent is not None else 2
        try:
            self.result = transfer_image(
                self.source,
                dest,
                self.image_id,
                delete_source=self.delete_box.isChecked(),
                generate_tags=self.generate_box.isChecked(),
                user_id=user_id,
            )
        except MissingTags as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            self._refresh_plan()
            return
        except DuplicateHash as dup:
            QMessageBox.warning(
                self,
                "imgdb",
                f"Hash already exists as image #{dup.image_id} on the destination.",
            )
            self._refresh_plan()
            return
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.dest_bottle = dest
        remember_session_transfer_dest(dest.base)
        remember_session_transfer_options(
            delete_source=self.delete_box.isChecked(),
            generate_tags=self.generate_box.isChecked(),
        )
        self._close_dests()
        self.accept()

    def reject(self) -> None:
        self._close_dests()
        super().reject()


class AliasesDialog(QDialog):
    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self.setWindowTitle("Edit aliases")
        self.resize(480, 360)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["alias", "tag"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        form = QHBoxLayout()
        self.alias_edit = QLineEdit()
        self.alias_edit.setPlaceholderText("alias")
        self.tag_edit = QLineEdit()
        self.tag_edit.setPlaceholderText("canonical tag")
        add = QPushButton("Add / update")
        add.clicked.connect(self._add)
        form.addWidget(self.alias_edit)
        form.addWidget(self.tag_edit)
        form.addWidget(add)
        layout.addLayout(form)
        rm = QPushButton("Delete selected")
        rm.clicked.connect(self._delete)
        layout.addWidget(rm)
        self._reload()

    def _reload(self):
        rows = list_aliases(self.bottle)
        self.table.setRowCount(len(rows))
        for i, (alias, _tid, name) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(alias))
            self.table.setItem(i, 1, QTableWidgetItem(name))

    def _add(self):
        try:
            upsert_alias(self.bottle, self.alias_edit.text(), self.tag_edit.text())
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.alias_edit.clear()
        self.tag_edit.clear()
        self._reload()

    def _delete(self):
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        delete_alias(self.bottle, item.text())
        self._reload()


class TagEditorDialog(QDialog):
    """Admin tag editor: name, category, and aliases."""

    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self._selected_id: int | None = None
        self._filling = False
        self.setWindowTitle("Edit Tags")
        self.resize(820, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Select a tag to edit its name and category. "
                "Renaming onto an existing tag or alias merges images. "
                "Aliases for the selected tag are listed below. "
                "Delete asks first, then removes the tag row, its aliases, "
                "and its image links."
            )
        )

        filter_row = QWidget()
        filter_l = QHBoxLayout(filter_row)
        filter_l.setContentsMargins(0, 0, 0, 0)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("filter by tag or alias…")
        self.filter_edit.textChanged.connect(self._reload_table)
        # Exact count, including 0. Blank shows every tag. Unused tags
        # stay in the database with their category and aliases.
        self.count_edit = QLineEdit()
        self.count_edit.setPlaceholderText("any")
        self.count_edit.setFixedWidth(72)
        self.count_edit.setToolTip(
            "Show only tags with this count. 0 lists unused tags. "
            "Leave blank to show every count. Tags are not deleted."
        )
        self.count_edit.textChanged.connect(self._reload_table)
        filter_l.addWidget(self.filter_edit, 1)
        filter_l.addWidget(QLabel("count"))
        filter_l.addWidget(self.count_edit)
        layout.addWidget(filter_row)

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["tag", "category", "count", "aliases"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        # Clicking an already-selected lone filter hit must still load it.
        self.table.itemClicked.connect(self._item_clicked)
        split.addWidget(self.table)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Name"))
        self.name_edit = QLineEdit()
        right_l.addWidget(self.name_edit)
        right_l.addWidget(QLabel("Category"))
        self.category = QComboBox()
        self.category.addItem("(none)", 0)
        for cat in list_tag_categories(bottle):
            self.category.addItem(cat["name"], cat["category_id"])
        right_l.addWidget(self.category)
        save = QPushButton("Save name / category")
        save.clicked.connect(self._save)
        right_l.addWidget(save)
        delete = QPushButton("Delete tag")
        delete.clicked.connect(self._delete)
        right_l.addWidget(delete)

        right_l.addWidget(QLabel("Aliases"))
        self.alias_list = QListWidget()
        right_l.addWidget(self.alias_list, 1)
        alias_row = QHBoxLayout()
        self.alias_edit = QLineEdit()
        self.alias_edit.setPlaceholderText("new alias")
        self.alias_edit.returnPressed.connect(self._add_alias)
        add_alias = QPushButton("Add")
        add_alias.clicked.connect(self._add_alias)
        del_alias = QPushButton("Remove")
        del_alias.clicked.connect(self._remove_alias)
        alias_row.addWidget(self.alias_edit, 1)
        alias_row.addWidget(add_alias)
        alias_row.addWidget(del_alias)
        right_l.addLayout(alias_row)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        right_l.addWidget(self.status)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        right_l.addWidget(close)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self._reload_table()

    def _reload_table(self) -> None:
        keep = self._selected_id
        try:
            count = parse_tag_count_filter(self.count_edit.text())
        except ValueError:
            rows: list[dict] = []
        else:
            rows = list_tags(
                self.bottle, self.filter_edit.text(), count=count
            )
        # Drop selection first so selectRow always emits when the lone
        # remaining row is still index 0 after a filter (Qt would no-op).
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        select_row = -1
        for i, tag in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(tag["tag_name"]))
            self.table.setItem(i, 1, QTableWidgetItem(tag["category_name"]))
            count_item = QTableWidgetItem(str(tag["count"]))
            count_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 2, count_item)
            self.table.setItem(
                i, 3, QTableWidgetItem(", ".join(tag["aliases"]))
            )
            self.table.item(i, 0).setData(Qt.UserRole, tag)
            if keep is not None and tag["tag_id"] == keep:
                select_row = i
        if select_row >= 0:
            self.table.selectRow(select_row)
        elif rows:
            self.table.selectRow(0)
        else:
            self._clear_editor()
            return
        # Always refresh the form from the visible selection; selection
        # signals alone miss same-index filter shrinks and single-row clicks.
        self._load_selected_row()

    def _clear_editor(self) -> None:
        self._filling = True
        self._selected_id = None
        self.name_edit.clear()
        self.alias_list.clear()
        self.alias_edit.clear()
        self._filling = False

    def _item_clicked(self, _item: QTableWidgetItem) -> None:
        self._load_selected_row()

    def _selection_changed(self) -> None:
        self._load_selected_row()

    def _load_selected_row(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._clear_editor()
            return
        row = items[0].row()
        head = self.table.item(row, 0)
        if head is None:
            self._clear_editor()
            return
        tag = head.data(Qt.UserRole)
        if not isinstance(tag, dict):
            self._clear_editor()
            return
        self._filling = True
        self._selected_id = int(tag["tag_id"])
        self.name_edit.setText(tag["tag_name"])
        cat_id = int(tag["category_id"] or 0)
        idx = self.category.findData(cat_id)
        # Unknown / cleared categories land on (none).
        self.category.setCurrentIndex(idx if idx >= 0 else 0)
        self.alias_list.clear()
        for alias in tag.get("aliases") or []:
            self.alias_list.addItem(alias)
        self._filling = False

    def _current_tag_name(self) -> str:
        return self.name_edit.text().strip().lower()

    def _save(self) -> None:
        if self._selected_id is None:
            return
        cat_id = self.category.currentData()
        try:
            result = update_tag(
                self.bottle,
                self._selected_id,
                name=self.name_edit.text(),
                category_id=int(cat_id) if cat_id is not None else None,
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = int(result["tag_id"])
        if result["merged"]:
            self.status.setText(
                f"Merged {result['old_name']!r} into {result['new_name']!r}."
            )
        elif result["new_name"] != result["old_name"]:
            self.status.setText(
                f"Renamed {result['old_name']!r} → {result['new_name']!r}."
            )
        else:
            self.status.setText(f"Saved {result['new_name']!r}.")
        self._reload_table()

    def _delete(self) -> None:
        if self._selected_id is None:
            return
        tag = self._selected_tag()
        name = str((tag or {}).get("tag_name") or "").strip()
        if not name:
            name = self.name_edit.text().strip()
        n_alias = len((tag or {}).get("aliases") or [])
        n_links = int((tag or {}).get("count") or 0)
        answer = QMessageBox.question(
            self,
            "imgdb",
            (
                f"Delete tag {name!r}?\n"
                "This removes the tag row, "
                f"{n_alias} alias(es), and {n_links} image link(s)."
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            result = delete_tag(self.bottle, self._selected_id)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = None
        self.status.setText(
            f"Deleted {result['tag_name']!r}: tag row, "
            f"{result['aliases_removed']} alias(es), "
            f"{result['links_removed']} image link(s)."
        )
        self._reload_table()

    def _selected_tag(self) -> dict | None:
        items = self.table.selectedItems()
        if not items:
            return None
        head = self.table.item(items[0].row(), 0)
        if head is None:
            return None
        tag = head.data(Qt.UserRole)
        return tag if isinstance(tag, dict) else None

    def _add_alias(self) -> None:
        if self._selected_id is None:
            return
        name = self._current_tag_name()
        alias = self.alias_edit.text().strip()
        if not name or not alias:
            return
        try:
            upsert_alias(self.bottle, alias, name)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.alias_edit.clear()
        self.status.setText(f"Added alias {alias.strip().lower()!r}.")
        self._reload_table()

    def _remove_alias(self) -> None:
        item = self.alias_list.currentItem()
        if item is None:
            return
        alias = item.text()
        try:
            delete_alias(self.bottle, alias)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.status.setText(f"Removed alias {alias!r}.")
        self._reload_table()


class CategoryEditorDialog(QDialog):
    """Admin editor for tag_categories (labels and colors)."""

    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self._selected_id: int | None = None
        self.setWindowTitle("Edit Categories")
        self.resize(720, 440)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Edit tag categories used in the tag tree and tag editor. "
                "Deleting a category clears it on tags (uncategorized / none)."
            )
        )

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["id", "singular", "plural", "color", "tags"]
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        split.addWidget(self.table)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Singular"))
        self.singular_edit = QLineEdit()
        right_l.addWidget(self.singular_edit)
        right_l.addWidget(QLabel("Plural"))
        self.plural_edit = QLineEdit()
        right_l.addWidget(self.plural_edit)
        right_l.addWidget(QLabel("orig_id"))
        self.orig_edit = QLineEdit()
        self.orig_edit.setPlaceholderText("optional machine id")
        right_l.addWidget(self.orig_edit)
        right_l.addWidget(QLabel("Color"))
        color_row = QHBoxLayout()
        self.color_edit = QLineEdit()
        self.color_edit.setPlaceholderText("#rrggbb")
        self.color_edit.textChanged.connect(self._sync_color_swatch)
        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(36, 28)
        self.color_btn.setToolTip("Pick color…")
        self.color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self.color_edit, 1)
        color_row.addWidget(self.color_btn)
        right_l.addLayout(color_row)
        self._sync_color_swatch(self.color_edit.text())
        save = QPushButton("Save")
        save.clicked.connect(self._save)
        right_l.addWidget(save)
        add = QPushButton("Add new category")
        add.clicked.connect(self._add)
        right_l.addWidget(add)
        delete = QPushButton("Delete (clear tags → none)")
        delete.clicked.connect(self._delete)
        right_l.addWidget(delete)
        right_l.addStretch(1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        right_l.addWidget(self.status)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        right_l.addWidget(close)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self._reload_table()

    def _parse_color(self, text: str) -> QColor:
        raw = (text or "").strip()
        if not raw:
            return QColor()
        color = QColor(raw)
        if color.isValid():
            return color
        if not raw.startswith("#"):
            color = QColor(f"#{raw}")
        return color if color.isValid() else QColor()

    def _sync_color_swatch(self, text: str = "") -> None:
        color = self._parse_color(text if text else self.color_edit.text())
        if color.isValid():
            self.color_btn.setStyleSheet(
                f"background-color: {color.name()}; border: 1px solid #444;"
            )
        else:
            self.color_btn.setStyleSheet(
                "background-color: #777; border: 1px solid #444;"
            )

    def _pick_color(self) -> None:
        initial = self._parse_color(self.color_edit.text())
        if not initial.isValid():
            initial = QColor("#888888")
        chosen = QColorDialog.getColor(initial, self, "Category color")
        if not chosen.isValid():
            return
        self.color_edit.setText(chosen.name())

    def _reload_table(self) -> None:
        keep = self._selected_id
        rows = list_tag_categories(self.bottle)
        self.table.setRowCount(len(rows))
        select_row = -1
        for i, row in enumerate(rows):
            id_item = QTableWidgetItem(str(row["category_id"]))
            id_item.setData(Qt.UserRole, row)
            if row["color"]:
                id_item.setForeground(QBrush(QColor(row["color"])))
            self.table.setItem(i, 0, id_item)
            self.table.setItem(i, 1, QTableWidgetItem(row["singular"] or row["name"]))
            self.table.setItem(i, 2, QTableWidgetItem(row["plural"]))
            color_item = QTableWidgetItem(row["color"])
            parsed = self._parse_color(row["color"])
            if parsed.isValid():
                color_item.setBackground(QBrush(parsed))
            self.table.setItem(i, 3, color_item)
            count_item = QTableWidgetItem(str(row["tag_count"]))
            count_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 4, count_item)
            if keep is not None and row["category_id"] == keep:
                select_row = i
        if select_row >= 0:
            self.table.selectRow(select_row)
        elif rows:
            self.table.selectRow(0)
        else:
            self._clear_editor()

    def _clear_editor(self) -> None:
        self._selected_id = None
        self.singular_edit.clear()
        self.plural_edit.clear()
        self.orig_edit.clear()
        self.color_edit.clear()
        self._sync_color_swatch("")

    def _selection_changed(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._clear_editor()
            return
        head = self.table.item(items[0].row(), 0)
        if head is None:
            self._clear_editor()
            return
        row = head.data(Qt.UserRole)
        if not isinstance(row, dict):
            self._clear_editor()
            return
        self._selected_id = int(row["category_id"])
        self.singular_edit.setText(row["singular"] or row["name"])
        self.plural_edit.setText(row["plural"])
        self.orig_edit.setText(row["orig_id"])
        self.color_edit.setText(row["color"])
        self._sync_color_swatch(row["color"])

    def _save(self) -> None:
        if self._selected_id is None:
            return
        try:
            result = update_tag_category(
                self.bottle,
                self._selected_id,
                singular=self.singular_edit.text(),
                plural=self.plural_edit.text(),
                orig_id=self.orig_edit.text(),
                color=self.color_edit.text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.status.setText(
            f"Saved category {result['category_id']}: {result['singular']!r}."
        )
        self._reload_table()

    def _add(self) -> None:
        singular = self.singular_edit.text().strip() or "New category"
        try:
            result = add_tag_category(
                self.bottle,
                singular=singular,
                plural=self.plural_edit.text(),
                orig_id=self.orig_edit.text(),
                color=self.color_edit.text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = int(result["category_id"])
        self.status.setText(f"Added category {result['category_id']}.")
        self._reload_table()

    def _delete(self) -> None:
        if self._selected_id is None:
            return
        try:
            result = delete_tag_category(self.bottle, self._selected_id)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = None
        self.status.setText(
            f"Deleted category {result['category_id']}; "
            f"cleared {result['tags_cleared']} tag(s)."
        )
        self._reload_table()


class RatingsEditorDialog(QDialog):
    """Admin editor for the canned ratings table."""

    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self._selected_id: int | None = None
        self.setWindowTitle("Edit Ratings")
        self.resize(640, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Edit rating labels used by the viewer and User Settings. "
                "Deleting a rating reassigns its images to Unrated (id 1)."
            )
        )

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["id", "code", "description", "images"]
        )
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        split.addWidget(self.table)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Code (1 char)"))
        self.code_edit = QLineEdit()
        self.code_edit.setMaxLength(1)
        right_l.addWidget(self.code_edit)
        right_l.addWidget(QLabel("Description"))
        self.desc_edit = QLineEdit()
        right_l.addWidget(self.desc_edit)
        save = QPushButton("Save")
        save.clicked.connect(self._save)
        right_l.addWidget(save)
        add = QPushButton("Add new rating")
        add.clicked.connect(self._add)
        right_l.addWidget(add)
        delete = QPushButton("Delete (reassign → 1)")
        delete.clicked.connect(self._delete)
        right_l.addWidget(delete)
        right_l.addStretch(1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        right_l.addWidget(self.status)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        right_l.addWidget(close)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self._reload_table()

    def _reload_table(self) -> None:
        keep = self._selected_id
        rows = list_ratings_detail(self.bottle)
        self.table.setRowCount(len(rows))
        select_row = -1
        for i, row in enumerate(rows):
            id_item = QTableWidgetItem(str(row["rating_id"]))
            id_item.setData(Qt.UserRole, row)
            self.table.setItem(i, 0, id_item)
            self.table.setItem(i, 1, QTableWidgetItem(row["orig_code"]))
            self.table.setItem(i, 2, QTableWidgetItem(row["description"]))
            count_item = QTableWidgetItem(str(row["image_count"]))
            count_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 3, count_item)
            if keep is not None and row["rating_id"] == keep:
                select_row = i
        if select_row >= 0:
            self.table.selectRow(select_row)
        elif rows:
            self.table.selectRow(0)
        else:
            self._clear_editor()

    def _clear_editor(self) -> None:
        self._selected_id = None
        self.code_edit.clear()
        self.desc_edit.clear()

    def _selection_changed(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._clear_editor()
            return
        head = self.table.item(items[0].row(), 0)
        if head is None:
            self._clear_editor()
            return
        row = head.data(Qt.UserRole)
        if not isinstance(row, dict):
            self._clear_editor()
            return
        self._selected_id = int(row["rating_id"])
        self.code_edit.setText(row["orig_code"])
        self.desc_edit.setText(row["description"])

    def _save(self) -> None:
        if self._selected_id is None:
            return
        try:
            result = update_rating(
                self.bottle,
                self._selected_id,
                description=self.desc_edit.text(),
                orig_code=self.code_edit.text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.status.setText(
            f"Saved rating {result['rating_id']}: {result['description']!r}."
        )
        self._reload_table()

    def _add(self) -> None:
        desc = self.desc_edit.text().strip() or "new rating"
        try:
            result = add_rating(
                self.bottle,
                description=desc,
                orig_code=self.code_edit.text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = int(result["rating_id"])
        self.status.setText(f"Added rating {result['rating_id']}.")
        self._reload_table()

    def _delete(self) -> None:
        if self._selected_id is None:
            return
        if self._selected_id == 1:
            QMessageBox.warning(self, "imgdb", "Cannot delete Unrated (id 1).")
            return
        try:
            result = delete_rating(self.bottle, self._selected_id, reassign_to=1)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = 1
        self.status.setText(
            f"Deleted rating {result['rating_id']}; "
            f"moved {result['images_moved']} image(s) to id 1."
        )
        self._reload_table()


class UsersEditorDialog(QDialog):
    """Admin editor for bottle users (name, password, class, ratings)."""

    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self._selected_id: int | None = None
        self._rating_boxes: list[QCheckBox] = []
        self.setWindowTitle("Edit Users")
        self.resize(760, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Create and edit accounts for this bottle. "
                "Passwords are stored plaintext (same as the Lazarus app). "
                "Blank visible-ratings means unrestricted."
            )
        )

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["id", "name", "class", "show_ratings"]
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        split.addWidget(self.table)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Name"))
        self.name_edit = QLineEdit()
        right_l.addWidget(self.name_edit)
        right_l.addWidget(QLabel("Password"))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        right_l.addWidget(self.password_edit)
        right_l.addWidget(QLabel("Class"))
        self.class_combo = QComboBox()
        for cls in list_user_classes(bottle):
            self.class_combo.addItem(cls["name"], cls["user_class_id"])
        right_l.addWidget(self.class_combo)

        right_l.addWidget(QLabel("Visible ratings"))
        ratings_box = QWidget()
        ratings_l = QVBoxLayout(ratings_box)
        ratings_l.setContentsMargins(0, 0, 0, 0)
        for rid, label in list_ratings(bottle):
            box = QCheckBox(f"{rid}: {label}")
            box.setProperty("rating_id", rid)
            self._rating_boxes.append(box)
            ratings_l.addWidget(box)
        if not self._rating_boxes:
            ratings_l.addWidget(QLabel("No ratings rows in this bottle."))
        right_l.addWidget(ratings_box)

        save = QPushButton("Save user")
        save.clicked.connect(self._save)
        right_l.addWidget(save)
        add = QPushButton("Add as new user")
        add.clicked.connect(self._add)
        right_l.addWidget(add)
        right_l.addStretch(1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        right_l.addWidget(self.status)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        right_l.addWidget(close)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self._reload_table()

    def _chosen_rating_ids(self) -> list[int]:
        return [
            int(box.property("rating_id"))
            for box in self._rating_boxes
            if box.isChecked()
        ]

    def _set_rating_boxes(self, show_ratings: str) -> None:
        allowed = parse_show_ratings(show_ratings)
        for box in self._rating_boxes:
            rid = int(box.property("rating_id"))
            box.setChecked(allowed is None or rid in allowed)

    def _show_ratings_text(self) -> str:
        all_ids = {int(box.property("rating_id")) for box in self._rating_boxes}
        return format_show_ratings(self._chosen_rating_ids(), all_ids=all_ids or None)

    def _reload_table(self) -> None:
        keep = self._selected_id
        rows = list_users(self.bottle)
        self.table.setRowCount(len(rows))
        select_row = -1
        for i, row in enumerate(rows):
            id_item = QTableWidgetItem(str(row["user_id"]))
            id_item.setData(Qt.UserRole, row)
            self.table.setItem(i, 0, id_item)
            self.table.setItem(i, 1, QTableWidgetItem(row["user_name"]))
            self.table.setItem(i, 2, QTableWidgetItem(row["class_name"]))
            shown = row["show_ratings"]
            if shown == "":
                shown = "(all)"
            elif shown == "-":
                shown = "(none)"
            self.table.setItem(i, 3, QTableWidgetItem(shown))
            if keep is not None and row["user_id"] == keep:
                select_row = i
        if select_row >= 0:
            self.table.selectRow(select_row)
        elif rows:
            self.table.selectRow(0)
        else:
            self._clear_editor()

    def _clear_editor(self) -> None:
        self._selected_id = None
        self.name_edit.clear()
        self.password_edit.clear()
        self._set_rating_boxes("")

    def _selection_changed(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._clear_editor()
            return
        head = self.table.item(items[0].row(), 0)
        if head is None:
            self._clear_editor()
            return
        row = head.data(Qt.UserRole)
        if not isinstance(row, dict):
            self._clear_editor()
            return
        self._selected_id = int(row["user_id"])
        self.name_edit.setText(row["user_name"])
        self.password_edit.setText(row["password"])
        idx = self.class_combo.findData(int(row["user_class_id"]))
        self.class_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._set_rating_boxes(row["show_ratings"])

    def _save(self) -> None:
        if self._selected_id is None:
            return
        class_id = self.class_combo.currentData()
        try:
            result = update_user(
                self.bottle,
                self._selected_id,
                name=self.name_edit.text(),
                password=self.password_edit.text(),
                user_class_id=int(class_id) if class_id is not None else None,
                show_ratings=self._show_ratings_text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.status.setText(f"Saved user {result['user_name']!r}.")
        self._reload_table()

    def _add(self) -> None:
        class_id = self.class_combo.currentData()
        try:
            result = create_user(
                self.bottle,
                self.name_edit.text(),
                password=self.password_edit.text(),
                user_class_id=int(class_id) if class_id is not None else 3,
                show_ratings=self._show_ratings_text(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._selected_id = int(result["user_id"])
        self.status.setText(f"Created user {result['user_name']!r}.")
        self._reload_table()


def _srgb_channel(value: int) -> float:
    s = value / 255.0
    if s <= 0.04045:
        return s / 12.92
    return ((s + 0.055) / 1.055) ** 2.4


def _relative_luminance(color: QColor) -> float:
    return (
        0.2126 * _srgb_channel(color.red())
        + 0.7152 * _srgb_channel(color.green())
        + 0.0722 * _srgb_channel(color.blue())
    )


def _contrast_ratio(fg: QColor, bg: QColor) -> float:
    lighter = max(_relative_luminance(fg), _relative_luminance(bg))
    darker = min(_relative_luminance(fg), _relative_luminance(bg))
    return (lighter + 0.05) / (darker + 0.05)


def _readable_on(fg: QColor, bg: QColor) -> QColor:
    """Keep the category hue, and shift it until the label stays readable."""
    if _contrast_ratio(fg, bg) >= 3.0:
        return QColor(fg)
    toward = (
        QColor("#000000")
        if _relative_luminance(bg) >= 0.5
        else QColor("#ffffff")
    )
    cur = QColor(fg)
    for _ in range(10):
        cur = QColor(
            (cur.red() * 2 + toward.red()) // 3,
            (cur.green() * 2 + toward.green()) // 3,
            (cur.blue() * 2 + toward.blue()) // 3,
        )
        if _contrast_ratio(cur, bg) >= 3.0:
            return cur
    return cur


class ImportFolderDialog(QDialog):
    """Pick a folder, tick path tokens and subdirectory names, preview, import."""

    def __init__(self, bottle: Bottle, user_id: int = 2, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self.user_id = user_id
        self.result = None
        self._path_boxes: list[QCheckBox] = []
        self._subdir_boxes: list[QCheckBox] = []
        self._segment_boxes: list[QCheckBox] = []
        self._excluded: set[Path] = set()
        self._source_key: Path | None = None
        self.setWindowTitle("Import folder")
        self.resize(760, 800)
        layout = QVBoxLayout(self)

        intro = QLabel(
            "Import media under a folder. That folder stays the root. "
            "Directory tokens are one list. Subdirectory names are a "
            "separate list after them. Uncheck a file in the preview to "
            "leave it out."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        path_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("folder to scan")
        self.path_edit.editingFinished.connect(self._reload_segments)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse)
        layout.addLayout(path_row)

        self.existing_tag_note = QLabel(
            "In both lists, colored names already exist as tags in this bottle."
        )
        self.existing_tag_note.setObjectName("existingTagNote")
        self.existing_tag_note.setWordWrap(True)
        layout.addWidget(self.existing_tag_note)

        self.path_group = QGroupBox("Directory tokens")
        self.path_group.setObjectName("pathGroup")
        path_outer = QVBoxLayout(self.path_group)
        path_caption = QLabel(
            "Path of the chosen folder. A checked part tags every file. "
            "Starts unchecked."
        )
        path_caption.setWordWrap(True)
        path_outer.addWidget(path_caption)
        self.path_host = QWidget()
        self.path_row = QHBoxLayout(self.path_host)
        self.path_row.setContentsMargins(0, 0, 0, 0)
        self.path_row.addStretch(1)
        path_scroll = QScrollArea()
        path_scroll.setWidgetResizable(True)
        path_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        path_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        path_scroll.setFixedHeight(52)
        path_scroll.setWidget(self.path_host)
        path_outer.addWidget(path_scroll)
        layout.addWidget(self.path_group)

        self.sub_group = QGroupBox("Subdirectory names")
        self.sub_group.setObjectName("subGroup")
        sub_outer = QVBoxLayout(self.sub_group)
        sub_caption = QLabel(
            "Folders under the chosen folder. Each name starts checked."
        )
        sub_caption.setWordWrap(True)
        sub_outer.addWidget(sub_caption)
        self.sub_host = QWidget()
        self.sub_col = QVBoxLayout(self.sub_host)
        self.sub_col.setContentsMargins(0, 0, 0, 0)
        self.sub_col.setSpacing(2)
        self.sub_col.addStretch(1)
        sub_scroll = QScrollArea()
        sub_scroll.setWidgetResizable(True)
        sub_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        sub_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        sub_scroll.setMinimumHeight(112)
        sub_scroll.setMaximumHeight(140)
        sub_scroll.setWidget(self.sub_host)
        sub_outer.addWidget(sub_scroll)
        layout.addWidget(self.sub_group)

        self.dup_box = QCheckBox(
            "If hash already exists, still apply path tags to that image"
        )
        layout.addWidget(self.dup_box)

        self.delete_inputs_box = QCheckBox(
            "Delete imported input files after a successful import"
        )
        self.delete_inputs_box.setChecked(False)
        self.delete_inputs_box.setToolTip(
            "Off by default. After a successful import, asks before "
            "removing those source files. No cancels the import "
            "(no new files, no tags, inputs stay). Files that failed stay."
        )
        layout.addWidget(self.delete_inputs_box)

        self.extra_tags_label = QLabel(
            "Additional tags for every file (optional, space-separated):"
        )
        layout.addWidget(self.extra_tags_label)
        self.extra_tags_edit = QLineEdit()
        self.extra_tags_edit.setPlaceholderText("forced tags applied to whole import")
        self.extra_tags_edit.textChanged.connect(self._update_preview)
        layout.addWidget(self.extra_tags_edit)

        layout.addWidget(
            QLabel("Predictive view (uncheck a file to leave it out):")
        )
        self.preview = QListWidget()
        self.preview.setMinimumHeight(120)
        self.preview.itemChanged.connect(self._preview_toggled)
        layout.addWidget(self.preview, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self._import)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._buttons = buttons

    def _browse(self):
        typed = self.path_edit.text().strip()
        start = typed or str(session_browse_dir())
        d = QFileDialog.getExistingDirectory(self, "Import folder", start)
        if not d:
            return
        remember_session_dir(d)
        self.path_edit.setText(d)
        self._reload_segments()

    def _source(self) -> Path | None:
        raw = self.path_edit.text().strip()
        if not raw:
            return None
        path = Path(raw).expanduser()
        return path if path.is_dir() else None

    def _segment_checks(self) -> list[tuple[str, bool]]:
        return [(b.text(), b.isChecked()) for b in self._segment_boxes]

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _clear_segments(self) -> None:
        self._clear_layout(self.path_row)
        self._clear_layout(self.sub_col)
        self._path_boxes = []
        self._subdir_boxes = []
        self._segment_boxes = []

    def _paint_existing_tag(
        self, box: QCheckBox, raw_color: str | None, background: QColor
    ) -> None:
        """Color a token whose name is already a tag. Others stay plain."""
        existing = bool(raw_color)
        display = ""
        stored = ""
        if existing:
            color = QColor(str(raw_color).strip())
            if not color.isValid():
                color = QColor("#888888")
            stored = color.name()
            display = _readable_on(color, background).name()
            box.setStyleSheet(f"QCheckBox {{ color: {display}; }}")
        else:
            box.setStyleSheet("")
        box.setProperty("existingTag", existing)
        box.setProperty("existingTagColor", stored)
        box.setProperty("existingTagDisplay", display)

        def _tip(
            checked: bool,
            box: QCheckBox = box,
            existing: bool = existing,
        ) -> None:
            if checked:
                text = "Tag"
            else:
                text = "Masked (not a tag) — toggle to change"
            if existing:
                text += ". Already a tag in this bottle"
            box.setToolTip(text)

        _tip(box.isChecked())
        box.toggled.connect(_tip)

    def _fill_token_boxes(
        self,
        layout,
        checks: list[tuple[str, bool]],
        colors: dict[str, str],
        background: QColor,
        *,
        separators: bool,
    ) -> list[QCheckBox]:
        boxes: list[QCheckBox] = []
        for i, (name, checked) in enumerate(checks):
            if separators and i:
                slash = QLabel("/")
                slash.setStyleSheet("color: gray;")
                layout.addWidget(slash)
            box = QCheckBox(name)
            box.setChecked(checked)
            self._paint_existing_tag(
                box, colors.get(name.strip().lower()), background
            )
            box.toggled.connect(self._update_preview)
            layout.addWidget(box)
            boxes.append(box)
        if separators:
            layout.addStretch(1)
        return boxes

    def _remember_source(self, source: Path | None) -> None:
        key: Path | None = None
        if source is not None:
            try:
                key = source.resolve()
            except OSError:
                key = source
        if key != self._source_key:
            self._source_key = key
            self._excluded.clear()

    def _reload_segments(self) -> None:
        self._clear_segments()
        source = self._source()
        self._remember_source(source)
        if source is None:
            self.path_row.addStretch(1)
            self.sub_col.addStretch(1)
            self._update_preview()
            return
        try:
            path_checks, sub_checks = segment_check_groups(source)
        except Exception as exc:
            self.status.setText(str(exc))
            self.path_row.addStretch(1)
            self.sub_col.addStretch(1)
            self._update_preview()
            return
        colors = existing_tag_colors(self.bottle)
        background = self.palette().color(QPalette.Window)
        self._path_boxes = self._fill_token_boxes(
            self.path_row, path_checks, colors, background, separators=True
        )
        if sub_checks:
            self._subdir_boxes = self._fill_token_boxes(
                self.sub_col, sub_checks, colors, background, separators=False
            )
        else:
            empty = QLabel("(no subdirectories)")
            empty.setStyleSheet("color: gray;")
            self.sub_col.addWidget(empty)
            self._subdir_boxes = []
        self.sub_col.addStretch(1)
        self._segment_boxes = self._path_boxes + self._subdir_boxes
        self._update_preview()

    def _preview_root(self, source: Path) -> Path:
        try:
            return source.resolve()
        except OSError:
            return source

    def _update_preview(self, *_args) -> None:
        source = self._source()
        self.preview.blockSignals(True)
        self.preview.clear()
        if source is None:
            self.preview.blockSignals(False)
            self.status.setText("Choose a folder to scan.")
            return
        try:
            items = plan_import(
                source,
                segment_checks=self._segment_checks(),
                extra_tags=self.extra_tags_edit.text(),
                exclude_paths=self._excluded,
            )
        except Exception as exc:
            row = QListWidgetItem(str(exc))
            row.setFlags(Qt.NoItemFlags)
            self.preview.addItem(row)
            self.preview.blockSignals(False)
            self.status.setText("")
            return
        root = self._preview_root(source)
        if not items:
            row = QListWidgetItem("(no media files found under this folder)")
            row.setFlags(Qt.NoItemFlags)
            self.preview.addItem(row)
        for item in items:
            try:
                rel = item.path.resolve().relative_to(root)
            except (ValueError, OSError):
                rel = item.path
            tag_s = " ".join(item.tags) if item.tags else "(no path tags)"
            try:
                ident = item.path.resolve()
            except OSError:
                ident = item.path
            row = QListWidgetItem(f"{rel}  →  {tag_s}")
            row.setFlags(
                Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
            )
            row.setCheckState(Qt.Checked if item.include else Qt.Unchecked)
            row.setData(Qt.UserRole, str(ident))
            self.preview.addItem(row)
        self.preview.blockSignals(False)
        self._refresh_count()

    def _preview_toggled(self, item: QListWidgetItem) -> None:
        raw = item.data(Qt.UserRole)
        if not raw:
            return
        path = Path(str(raw))
        try:
            key = path.resolve()
        except OSError:
            key = path
        if item.checkState() == Qt.Checked:
            self._excluded.discard(key)
            self._excluded.discard(path)
        else:
            self._excluded.add(key)
        self._refresh_count()

    def _selected_preview_paths(self) -> tuple[list[Path], list[Path]]:
        """Return ``(included, excluded)`` paths from the preview checks."""
        included: list[Path] = []
        excluded: list[Path] = []
        for i in range(self.preview.count()):
            row = self.preview.item(i)
            raw = row.data(Qt.UserRole)
            if not raw:
                continue
            path = Path(str(raw))
            if row.checkState() == Qt.Checked:
                included.append(path)
            else:
                excluded.append(path)
        return included, excluded

    def _refresh_count(self) -> None:
        included, excluded = self._selected_preview_paths()
        total = len(included) + len(excluded)
        self.status.setText(
            f"{len(included)} of {total} file(s) would be imported "
            f"into {self.bottle.base.name}."
        )

    def _import(self):
        source = self._source()
        if source is None:
            QMessageBox.warning(self, "imgdb", "Choose an existing folder.")
            return
        remember_session_dir(source)
        checks = self._segment_checks()
        _included, excluded = self._selected_preview_paths()
        on_dup = "tag" if self.dup_box.isChecked() else "skip"
        self._buttons.setEnabled(False)
        self.status.setText("Importing…")
        QApplication.processEvents()
        # Taken first so No can undo subdirectory tags and new rows.
        snap = (
            self._catalog_snapshot()
            if self.delete_inputs_box.isChecked()
            else None
        )
        try:
            result = import_folder(
                self.bottle,
                source,
                segment_checks=checks,
                extra_tags=self.extra_tags_edit.text(),
                exclude_paths=excluded,
                user_id=self.user_id,
                on_duplicate=on_dup,
            )
        except Exception as exc:
            self._buttons.setEnabled(True)
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.result = result
        delete_note = self._maybe_delete_inputs(source, result, snap)
        if delete_note is None:
            self.result = None
            self._buttons.setEnabled(True)
            self.status.setText("Import cancelled.")
            return
        parts = [
            f"Added {result.added_count}",
            f"skipped duplicates {len(result.skipped_dup)}",
        ]
        if result.tagged_existing_count:
            parts.append(f"tagged existing {result.tagged_existing_count}")
        if result.errors:
            parts.append(f"errors {len(result.errors)}")
        if excluded:
            parts.append(f"left out {len(excluded)}")
        if delete_note:
            parts.append(delete_note)
        QMessageBox.information(self, "imgdb", "; ".join(parts) + ".")
        self.accept()

    def _catalog_snapshot(self) -> dict:
        return _catalog_snapshot(self.bottle)

    def _undo_import(self, snap: dict) -> None:
        _undo_import(self.bottle, snap)

    def _maybe_delete_inputs(
        self, source: Path, result, snap: dict | None
    ) -> str | None:
        """Confirm, then delete inputs that imported.

        Empty string when the option is off. ``None`` when No cancelled the
        import (new files and tags removed, input files kept).
        """
        if not self.delete_inputs_box.isChecked():
            return ""
        return _confirm_delete_inputs(self, self.bottle, source, result, snap)


def _media_file_filter() -> str:
    exts = " ".join(f"*{ext}" for ext in sorted(IMPORT_EXTS))
    return f"Media ({exts});;All files (*)"


def _catalog_snapshot(bottle: Bottle) -> dict:
    """Image ids, tag ids, and links from before this import."""
    conn = bottle.conn
    return {
        "images": {
            int(row[0]) for row in conn.execute("SELECT image_id FROM images")
        },
        "tags": {int(row[0]) for row in conn.execute("SELECT tag_id FROM tags")},
        "links": {
            (int(row[0]), int(row[1]))
            for row in conn.execute("SELECT image_id, tag_id FROM image_tags")
        },
    }


def _undo_import(bottle: Bottle, snap: dict) -> None:
    """Drop rows this import added, including tags taken from the import.

    Input files are not touched. Tag rows that already existed stay, even
    if this import was their only new link.
    """
    conn = bottle.conn
    new_ids = [
        int(row[0])
        for row in conn.execute("SELECT image_id FROM images")
        if int(row[0]) not in snap["images"]
    ]
    for image_id in new_ids:
        delete_image(bottle, image_id)
    stale = [
        (int(image_id), int(tag_id))
        for image_id, tag_id in conn.execute(
            "SELECT image_id, tag_id FROM image_tags"
        )
        if (int(image_id), int(tag_id)) not in snap["links"]
    ]
    touched: set[int] = set()
    for image_id, tag_id in stale:
        conn.execute(
            "DELETE FROM image_tags WHERE image_id=? AND tag_id=?",
            (image_id, tag_id),
        )
        touched.add(tag_id)
    if touched:
        placeholders = ",".join("?" * len(touched))
        conn.execute(
            f"""
            UPDATE tags SET count = (
                SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
            )
            WHERE tag_id IN ({placeholders})
            """,
            list(touched),
        )
    for row in conn.execute("SELECT tag_id FROM tags"):
        tag_id = int(row[0])
        if tag_id in snap["tags"]:
            continue
        count = int(
            conn.execute(
                "SELECT COUNT(*) FROM image_tags WHERE tag_id=?", (tag_id,)
            ).fetchone()[0]
        )
        if count == 0:
            conn.execute("DELETE FROM tags WHERE tag_id=?", (tag_id,))
        else:
            conn.execute(
                "UPDATE tags SET count=? WHERE tag_id=?", (count, tag_id)
            )
    conn.commit()


def _confirm_delete_inputs(
    parent,
    bottle: Bottle,
    source: Path,
    result,
    snap: dict | None,
) -> str | None:
    """Confirm, then delete inputs that imported.

    Empty string when there is nothing to delete. ``None`` when No cancelled
    the import (new files and tags removed, input files kept).
    """
    doomed = successful_input_paths(result)
    if not doomed:
        return "no input files deleted"
    answer = QMessageBox.question(
        parent,
        "imgdb",
        (
            f"Delete {len(doomed)} imported input file(s) under {source}?\n"
            "Files that failed to import are kept. This cannot be undone."
        ),
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.No,
    )
    if answer != QMessageBox.Yes:
        if snap is None:
            raise RuntimeError("import snapshot missing; cannot cancel")
        _undo_import(bottle, snap)
        return None
    deleted = delete_imported_inputs(
        source,
        doomed,
        protect_roots=[
            bottle.base,
            bottle.data_dir,
            bottle.images_dir,
            bottle.thumbs_dir,
        ],
    )
    result.deleted_inputs = deleted.deleted
    result.delete_errors = deleted.errors
    note = f"deleted {len(deleted.deleted)} input file(s)"
    if deleted.errors:
        note += f", delete errors {len(deleted.errors)}"
    return note


class ImportDialog(QDialog):
    """Import one file, a folder, or one file with tags parsed from its name."""

    MODE_FILE = "file"
    MODE_FOLDER = "folder"
    MODE_FILENAME = "filename"

    def __init__(self, bottle: Bottle, user_id: int = 2, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self.user_id = user_id
        self.result = None
        self._filename_boxes: list[QCheckBox] = []
        self._filename_loaded_path: Path | None = None
        self.setWindowTitle("Import")
        self.resize(760, 820)
        layout = QVBoxLayout(self)

        intro = QLabel(
            "Choose how to import. Single file is the first default. Folder "
            "import keeps directory tokens and subdirectory names. Filename "
            "tags are suggestions parsed from the name of the file you pick. "
            "Tags, duplicate tagging, and delete-after-import apply to every "
            "mode. The last mode and those shared options stay for this session."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        mode_row = QHBoxLayout()
        self.mode_file = QRadioButton("Single file")
        self.mode_folder = QRadioButton("Folder")
        self.mode_filename = QRadioButton("Single file, tags from filename")
        self.mode_file.setChecked(True)
        self.mode_file.setToolTip("Import one file. Tags from the filename stay off.")
        self.mode_folder.setToolTip(
            "Import a folder. Directory tokens, subdirectory names, "
            "and file toggles stay as they are."
        )
        self.mode_filename.setToolTip(
            "Import one file and suggest tags parsed from its filename"
        )
        mode_row.addWidget(self.mode_file)
        mode_row.addWidget(self.mode_folder)
        mode_row.addWidget(self.mode_filename)
        mode_row.addStretch(1)
        layout.addLayout(mode_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_file_page())
        self.folder_dlg = ImportFolderDialog(
            bottle, user_id=user_id, parent=self
        )
        self.folder_dlg.setWindowFlags(Qt.Widget)
        self.folder_dlg._buttons.hide()
        self.folder_dlg.dup_box.hide()
        self.folder_dlg.delete_inputs_box.hide()
        self.folder_dlg.extra_tags_label.hide()
        self.folder_dlg.extra_tags_edit.hide()
        self.stack.addWidget(self.folder_dlg)
        self.stack.addWidget(self._build_filename_page())
        layout.addWidget(self.stack, 1)

        self.dup_box = QCheckBox(
            "If hash already exists, still apply tags to that image"
        )
        layout.addWidget(self.dup_box)
        self.delete_inputs_box = QCheckBox(
            "Delete imported input files after a successful import"
        )
        self.delete_inputs_box.setChecked(False)
        self.delete_inputs_box.setToolTip(
            "Off by default. After a successful import, asks before "
            "removing those source files. No cancels the import "
            "(no new files, no tags, inputs stay). Files that failed "
            "or were skipped as duplicates stay."
        )
        layout.addWidget(self.delete_inputs_box)
        layout.addWidget(
            QLabel("Additional tags for every file (optional, space-separated):")
        )
        self.extra_tags_edit = QLineEdit()
        self.extra_tags_edit.setPlaceholderText("forced tags applied to this import")
        self.extra_tags_edit.textChanged.connect(self._sync_folder_common_options)
        layout.addWidget(self.extra_tags_edit)

        self.status = QLabel("Choose a file to import.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self._import)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._buttons = buttons

        self.mode_file.toggled.connect(self._mode_changed)
        self.mode_folder.toggled.connect(self._mode_changed)
        self.mode_filename.toggled.connect(self._mode_changed)
        self.dup_box.toggled.connect(self._sync_folder_common_options)
        self.delete_inputs_box.toggled.connect(self._sync_folder_common_options)
        self._restore_session_prefs()
        self._mode_changed()

    def current_mode(self) -> str:
        if self.mode_folder.isChecked():
            return self.MODE_FOLDER
        if self.mode_filename.isChecked():
            return self.MODE_FILENAME
        return self.MODE_FILE

    def _build_file_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = QLabel(
            "Import one media file. Tags from the filename are not applied. "
            "Additional tags below still apply."
        )
        caption.setWordWrap(True)
        layout.addWidget(caption)
        path_row = QHBoxLayout()
        self.file_edit = QLineEdit()
        self.file_edit.setPlaceholderText("file to import")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_file)
        path_row.addWidget(self.file_edit, 1)
        path_row.addWidget(browse)
        layout.addLayout(path_row)
        layout.addStretch(1)
        return page

    def _build_filename_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = QLabel(
            "Import one file. Tags are parsed from the filename you picked, "
            "not fetched from a board. Uncheck a suggestion to leave it off. "
            "Redo suggestions parses that same file again."
        )
        caption.setWordWrap(True)
        layout.addWidget(caption)
        path_row = QHBoxLayout()
        self.filename_edit = QLineEdit()
        self.filename_edit.setPlaceholderText("file whose name may hold tags")
        self.filename_edit.editingFinished.connect(self._reload_filename_tags)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_filename)
        path_row.addWidget(self.filename_edit, 1)
        path_row.addWidget(browse)
        layout.addLayout(path_row)

        self.filename_note = QLabel(
            "Pick a file to parse tag suggestions from its name."
        )
        self.filename_note.setWordWrap(True)
        layout.addWidget(self.filename_note)

        btn_row = QHBoxLayout()
        self.redo_btn = QPushButton("Redo suggestions")
        self.redo_btn.setToolTip(
            "Parse tags from this file's name again and reset the toggles"
        )
        self.redo_btn.clicked.connect(self._redo_filename_tags)
        self.check_all_btn = QPushButton("Check all")
        self.check_all_btn.clicked.connect(lambda: self._set_filename_checks(True))
        self.uncheck_all_btn = QPushButton("Uncheck all")
        self.uncheck_all_btn.setToolTip("Turn every filename tag suggestion off")
        self.uncheck_all_btn.clicked.connect(
            lambda: self._set_filename_checks(False)
        )
        btn_row.addWidget(self.redo_btn)
        btn_row.addWidget(self.check_all_btn)
        btn_row.addWidget(self.uncheck_all_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.filename_group = QGroupBox("Filename tag suggestions")
        group_outer = QVBoxLayout(self.filename_group)
        self.filename_host = QWidget()
        self.filename_col = QVBoxLayout(self.filename_host)
        self.filename_col.setContentsMargins(0, 0, 0, 0)
        self.filename_col.setSpacing(2)
        self.filename_col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(140)
        scroll.setWidget(self.filename_host)
        group_outer.addWidget(scroll)
        layout.addWidget(self.filename_group, 1)
        return page

    def _restore_session_prefs(self) -> None:
        mode, dup_on, delete_on = session_import_prefs()
        self.dup_box.setChecked(dup_on)
        self.delete_inputs_box.setChecked(delete_on)
        if mode == self.MODE_FOLDER:
            self.mode_folder.setChecked(True)
        elif mode == self.MODE_FILENAME:
            self.mode_filename.setChecked(True)
        else:
            self.mode_file.setChecked(True)
        self._sync_folder_common_options()

    def _remember_session_prefs(self) -> None:
        remember_session_import(
            mode=self.current_mode(),
            tag_duplicate=self.dup_box.isChecked(),
            delete_inputs=self.delete_inputs_box.isChecked(),
        )

    def _sync_folder_common_options(self, *_args) -> None:
        self.folder_dlg.dup_box.setChecked(self.dup_box.isChecked())
        self.folder_dlg.delete_inputs_box.setChecked(
            self.delete_inputs_box.isChecked()
        )
        self.folder_dlg.extra_tags_edit.setText(self.extra_tags_edit.text())

    def done(self, result: int) -> None:
        self._remember_session_prefs()
        super().done(result)

    def _mode_changed(self, *_args) -> None:
        mode = self.current_mode()
        if mode == self.MODE_FOLDER:
            self.stack.setCurrentWidget(self.folder_dlg)
            self.status.setText("Choose a folder to scan.")
            self.folder_dlg.show()
            return
        if mode == self.MODE_FILENAME:
            self.stack.setCurrentIndex(2)
            self._reload_filename_tags()
            return
        self.stack.setCurrentIndex(0)
        self.status.setText("Choose a file to import.")

    def _browse_start(self, typed: str) -> str:
        return typed or str(session_browse_dir())

    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import file",
            self._browse_start(self.file_edit.text().strip()),
            _media_file_filter(),
        )
        if not path:
            return
        remember_session_dir(path)
        self.file_edit.setText(path)

    def _browse_filename(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import file with filename tags",
            self._browse_start(self.filename_edit.text().strip()),
            _media_file_filter(),
        )
        if not path:
            return
        remember_session_dir(path)
        self.filename_edit.setText(path)
        self._reload_filename_tags()

    def _file_path(self, edit: QLineEdit) -> Path | None:
        raw = edit.text().strip()
        if not raw:
            return None
        path = Path(raw).expanduser()
        return path if path.is_file() else None

    def _clear_filename_boxes(self) -> None:
        while self.filename_col.count():
            item = self.filename_col.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._filename_boxes = []

    def _paint_filename_tag(
        self, box: QCheckBox, raw_color: str | None, background: QColor
    ) -> None:
        existing = bool(raw_color)
        if existing:
            color = QColor(str(raw_color).strip())
            if not color.isValid():
                color = QColor("#888888")
            display = _readable_on(color, background).name()
            box.setStyleSheet(f"QCheckBox {{ color: {display}; }}")
            box.setToolTip("Already a tag in this bottle")
        else:
            box.setStyleSheet("")
            box.setToolTip("Filename tag suggestion")
        box.setProperty("existingTag", existing)

        def _tip(checked: bool, box: QCheckBox = box, existing: bool = existing) -> None:
            if checked:
                text = "Tag"
            else:
                text = "Off — toggle to apply this suggestion"
            if existing:
                text += ". Already a tag in this bottle"
            box.setToolTip(text)

        _tip(box.isChecked())
        box.toggled.connect(_tip)

    def _redo_filename_tags(self) -> None:
        self._reload_filename_tags(reset=True)

    def _filename_path_key(self, path: Path | None) -> Path | None:
        if path is None:
            return None
        try:
            return path.resolve()
        except OSError:
            return path

    def _reload_filename_tags(self, reset: bool = False) -> None:
        path = self._file_path(self.filename_edit)
        key = self._filename_path_key(path)
        # Leaving the path field fires editingFinished. Reloading the same
        # file would recreate the boxes and turn unchecked suggestions back on.
        if not reset and key is not None and key == self._filename_loaded_path:
            return
        self._clear_filename_boxes()
        self._filename_loaded_path = key
        if path is None:
            self.filename_col.addStretch(1)
            self.filename_note.setText(
                "Pick a file to parse tag suggestions from its name."
            )
            self.status.setText("Choose a file to import.")
            return
        parsed = parse_filename_tags(path.name)
        checks = suggest_filename_checks(path.name)
        colors = existing_tag_colors(self.bottle)
        background = self.palette().color(QPalette.Window)
        if parsed.board_style:
            self.filename_note.setText(
                "Board-style filename. Suggestions start on. "
                "Uncheck a tag to leave it off, or Uncheck all."
            )
        elif checks:
            self.filename_note.setText(
                "This name is not a board-style tag dump. "
                "Tokens from the filename are listed and start off. "
                "Check any you want, or Uncheck all to leave them off."
            )
        else:
            self.filename_note.setText(
                "No tag tokens were parsed from this filename. "
                "The file can still be imported."
            )
        if checks:
            for name, checked in checks:
                box = QCheckBox(name)
                box.setChecked(checked)
                self._paint_filename_tag(
                    box, colors.get(name.strip().lower()), background
                )
                box.toggled.connect(self._refresh_filename_status)
                self.filename_col.addWidget(box)
                self._filename_boxes.append(box)
        else:
            empty = QLabel("(no filename tags)")
            empty.setStyleSheet("color: gray;")
            self.filename_col.addWidget(empty)
        self.filename_col.addStretch(1)
        self._refresh_filename_status()

    def _refresh_filename_status(self, *_args) -> None:
        on = sum(1 for box in self._filename_boxes if box.isChecked())
        self.status.setText(
            f"{on} of {len(self._filename_boxes)} filename tag suggestion(s) on."
        )

    def _set_filename_checks(self, checked: bool) -> None:
        for box in self._filename_boxes:
            box.setChecked(checked)
        self._refresh_filename_status()

    def filename_checks(self) -> list[tuple[str, bool]]:
        return [(box.text(), box.isChecked()) for box in self._filename_boxes]

    def _import(self) -> None:
        mode = self.current_mode()
        if mode == self.MODE_FOLDER:
            self._sync_folder_common_options()
            self.folder_dlg._import()
            if self.folder_dlg.result is not None:
                self.result = self.folder_dlg.result
                self.accept()
            return
        if mode == self.MODE_FILENAME:
            self._import_filename()
            return
        self._import_single()

    def _finish_one(self, result, *, left_tags: str) -> None:
        self.result = result
        if result.errors and not result.added and not result.tagged_existing:
            self.result = None
            QMessageBox.warning(self, "imgdb", result.errors[0][1])
            return
        parts = [f"Added {result.added_count}"]
        if result.skipped_dup:
            parts.append(f"skipped duplicates {len(result.skipped_dup)}")
        if result.tagged_existing_count:
            parts.append(f"tagged existing {result.tagged_existing_count}")
        if result.errors:
            parts.append(f"errors {len(result.errors)}")
        if left_tags:
            parts.append(left_tags)
        QMessageBox.information(self, "imgdb", "; ".join(parts) + ".")
        self.accept()

    def _import_single(self) -> None:
        path = self._file_path(self.file_edit)
        if path is None:
            QMessageBox.warning(self, "imgdb", "Choose an existing file.")
            return
        ext = "." + path.suffix.lstrip(".").lower()
        if ext not in IMPORT_EXTS:
            QMessageBox.warning(self, "imgdb", "Choose a media file.")
            return
        remember_session_dir(path)
        tags = _parse_extra_tags(self.extra_tags_edit.text())
        on_dup = "tag" if self.dup_box.isChecked() else "skip"
        self._buttons.setEnabled(False)
        self.status.setText("Importing…")
        QApplication.processEvents()
        snap = (
            _catalog_snapshot(self.bottle)
            if self.delete_inputs_box.isChecked()
            else None
        )
        try:
            result = import_one_file(
                self.bottle,
                path,
                tags=tags,
                user_id=self.user_id,
                on_duplicate=on_dup,
            )
        except Exception as exc:
            self._buttons.setEnabled(True)
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._buttons.setEnabled(True)
        if result.errors and not result.added and not result.tagged_existing:
            self.result = None
            QMessageBox.warning(self, "imgdb", result.errors[0][1])
            return
        delete_note = self._maybe_delete_one(path, result, snap)
        if delete_note is None:
            self.result = None
            self.status.setText("Import cancelled.")
            return
        note = f"tags {len(tags)}" if tags else "no tags"
        if delete_note:
            note = f"{note}; {delete_note}"
        self._finish_one(result, left_tags=note)

    def _import_filename(self) -> None:
        path = self._file_path(self.filename_edit)
        if path is None:
            QMessageBox.warning(self, "imgdb", "Choose an existing file.")
            return
        ext = "." + path.suffix.lstrip(".").lower()
        if ext not in IMPORT_EXTS:
            QMessageBox.warning(self, "imgdb", "Choose a media file.")
            return
        remember_session_dir(path)
        tags = _with_extra_tags(
            checked_filename_tags(self.filename_checks()),
            self.extra_tags_edit.text(),
        )
        on_dup = "tag" if self.dup_box.isChecked() else "skip"
        self._buttons.setEnabled(False)
        self.status.setText("Importing…")
        QApplication.processEvents()
        snap = (
            _catalog_snapshot(self.bottle)
            if self.delete_inputs_box.isChecked()
            else None
        )
        try:
            result = import_one_file(
                self.bottle,
                path,
                tags=tags,
                user_id=self.user_id,
                on_duplicate=on_dup,
            )
        except Exception as exc:
            self._buttons.setEnabled(True)
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._buttons.setEnabled(True)
        if result.errors and not result.added and not result.tagged_existing:
            self.result = None
            QMessageBox.warning(self, "imgdb", result.errors[0][1])
            return
        delete_note = self._maybe_delete_one(path, result, snap)
        if delete_note is None:
            self.result = None
            self.status.setText("Import cancelled.")
            return
        note = f"filename tags {len(tags)}" if tags else "no filename tags"
        if delete_note:
            note = f"{note}; {delete_note}"
        self._finish_one(result, left_tags=note)

    def _maybe_delete_one(self, path: Path, result, snap: dict | None) -> str | None:
        if not self.delete_inputs_box.isChecked():
            return ""
        return _confirm_delete_inputs(
            self, self.bottle, path.parent, result, snap
        )


class Main(QMainWindow):
    def __init__(self, bottle: Bottle, user: User):
        super().__init__()
        self.bottle = bottle
        self.user = user
        self.user_id = user.user_id
        self.setWindowTitle(f"imgdb — {bottle.base.name} ({user.name})")
        self.resize(1100, 720)
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction("Change User", self._change_user)
        file_menu.addAction("User Settings…", self._user_settings)
        file_menu.addSeparator()
        bottles = file_menu.addMenu("Bottles")
        bottles.addAction("Change Bottle…", self.switch_bottle)
        bottles.addAction("New Bottle…", self._new_bottle)
        bottles.addAction("Rename Bottle…", self._rename_bottle)
        bottles.addAction("Add Bottle from Path…", self._add_bottle_from_path)
        bottles.addAction("Library Root…", self._library_root)
        bottles.addAction("Repair Bottle Paths…", self._repair_bottle_paths)
        file_menu.addSeparator()
        file_menu.addAction("Exit", self.close)

        window_menu = self.menuBar().addMenu("&Window")
        window_menu.addAction("Image View", self._show_image_view)
        window_menu.addAction("Search View", self._show_search_view)
        window_menu.addSeparator()
        self.id_nav_act = window_menu.addAction("ID Navigation")
        self.id_nav_act.setCheckable(True)
        self.id_nav_act.setChecked(user.is_admin)
        self.id_nav_act.setToolTip(
            "Go to image id and First/Prior/Next/Last (on by default for Admin)"
        )
        self.id_nav_act.toggled.connect(self._toggle_id_nav)
        # Back-compat name for tests / older references.
        self.catalog_act = self.id_nav_act

        self.admin_menu = self.menuBar().addMenu("&Admin")
        editors = self.admin_menu.addMenu("Editors")
        editors.addAction("Aliases…", self._aliases)
        editors.addAction("Tags…", self._edit_tags)
        editors.addAction("Categories…", self._edit_categories)
        editors.addAction("Ratings…", self._edit_ratings)
        editors.addAction("Users…", self._edit_users)
        admin_tools = self.admin_menu.addMenu("Tools")
        admin_tools.addAction("Backup Database", self._backup)
        admin_tools.addAction("Recount Tags", self._recount)
        admin_tools.addAction("Query…", self._query)
        self.admin_menu.menuAction().setVisible(user.is_admin)

        iid = first_image_id(bottle, user.show_ratings)
        rec = get_image(bottle, iid) if iid is not None else None
        self.viewer = Viewer(
            bottle,
            rec,
            self,
            on_tag_click=self._search_tag,
            on_search=self._show_search_view,
            user_id=user.user_id,
            on_changed=self.run_search,
            show_ratings=user.show_ratings,
            is_admin=user.is_admin,
            id_nav_visible=user.is_admin,
        )
        self.viewer._on_id_nav_toggled = self._sync_id_nav_action

        self.search_page = QWidget()
        v = QVBoxLayout(self.search_page)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "tags · -tag · ~a ~b · tag* · rating:safe · id:.. · order:…  (empty = recent)"
        )
        self.search.returnPressed.connect(self.run_search)
        go = QPushButton("Search")
        go.clicked.connect(self.run_search)
        help_btn = QPushButton("?")
        help_btn.setMaximumWidth(32)
        help_btn.setToolTip("Search cheatsheet")
        help_btn.clicked.connect(self._search_help)
        self.find_file_btn = QPushButton("Find by file…")
        self.find_file_btn.setToolTip(
            "Hash an existing file and fill the query with md5: (does not import)"
        )
        self.find_file_btn.clicked.connect(self._find_by_file)
        switch = QPushButton("Bottle…")
        switch.clicked.connect(self.switch_bottle)
        add = QPushButton("Add File")
        add.clicked.connect(self.add_file)
        row.addWidget(self.search, 1)
        row.addWidget(go)
        row.addWidget(help_btn)
        row.addWidget(self.find_file_btn)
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
        pager = QHBoxLayout()
        self.page_edit = QLineEdit()
        self.page_edit.setMaximumWidth(60)
        self.page_edit.returnPressed.connect(self._goto_page)
        for cap, slot, tip in (
            ("First", lambda: self._set_page(1), "First page"),
            ("←", self._prior_page, "Prior page (Left)"),
            ("→", self._next_page, "Next page (Right)"),
            ("Last", self._last_page, "Last page"),
        ):
            b = QPushButton(cap)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            pager.addWidget(b)
        pager.addWidget(QLabel("Page"))
        pager.addWidget(self.page_edit)
        go_page = QPushButton("Go to")
        go_page.clicked.connect(self._goto_page)
        pager.addWidget(go_page)
        pager.addWidget(QLabel("Per page"))
        self.page_size_combo = QComboBox()
        for n in (10, 20, 50, 100):
            self.page_size_combo.addItem(str(n), n)
        self.page_size_combo.setCurrentIndex(0)
        self.page_size_combo.currentIndexChanged.connect(self._page_size_changed)
        pager.addWidget(self.page_size_combo)
        pager.addStretch(1)
        v.addLayout(pager)
        self.status = QLabel()
        v.addWidget(self.status)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.viewer)
        self.stack.addWidget(self.search_page)
        self.setCentralWidget(self.stack)

        self.hits: list[dict] = []
        self.page = 1
        self.page_size = PAGE_SIZE
        self._install_search_shortcuts()
        self.run_search()
        # Admins start on Image View with ID nav; others on Search (tags still shown).
        if user.is_admin:
            self._show_image_view()
        else:
            self._show_search_view()

    def _toggle_id_nav(self, checked: bool) -> None:
        self.viewer.set_id_nav_visible(checked)
        if checked:
            self._show_image_view()

    def _sync_id_nav_action(self, visible: bool) -> None:
        self.id_nav_act.blockSignals(True)
        self.id_nav_act.setChecked(visible)
        self.id_nav_act.blockSignals(False)

    def _toggle_catalog_panel(self, checked: bool) -> None:
        self._toggle_id_nav(checked)

    def _sync_catalog_action(self, visible: bool) -> None:
        self._sync_id_nav_action(visible)

    def _backup(self):
        try:
            dest = backup_database(self.bottle)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        QMessageBox.information(self, "imgdb", f"Wrote {dest}")

    def _aliases(self):
        AliasesDialog(self.bottle, self).exec_()

    def _edit_tags(self):
        TagEditorDialog(self.bottle, self).exec_()
        self.run_search()
        if self.viewer.rec is not None:
            self.viewer._fill_tags()

    def _edit_categories(self):
        CategoryEditorDialog(self.bottle, self).exec_()
        self.run_search()
        if self.viewer.rec is not None:
            self.viewer._fill_tags()

    def _edit_ratings(self):
        RatingsEditorDialog(self.bottle, self).exec_()
        self.viewer._reload_ratings()
        self.run_search()

    def _edit_users(self):
        UsersEditorDialog(self.bottle, self).exec_()
        # Refresh current session if this account's row was edited.
        row = self.bottle.conn.execute(
            """
            SELECT u.user_name, u.show_ratings, c.is_admin
            FROM users u
            LEFT JOIN user_classes c ON c.user_class_id = u.user_class_id
            WHERE u.user_id=?
            """,
            (self.user.user_id,),
        ).fetchone()
        if row is not None:
            self.user.name = str(row["user_name"])
            self.user.show_ratings = row["show_ratings"] or ""
            self.user.is_admin = (row["is_admin"] or "N").upper() == "Y"
            self.viewer.show_ratings = self.user.show_ratings
            self.viewer.is_admin = self.user.is_admin
            self.viewer.set_id_nav_visible(self.user.is_admin)
            self._sync_id_nav_action(self.user.is_admin)
            self.admin_menu.menuAction().setVisible(self.user.is_admin)
            self.setWindowTitle(
                f"imgdb — {self.bottle.base.name} ({self.user.name})"
            )
        self.run_search()

    def _recount(self):
        try:
            n = recount_tags(self.bottle)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        QMessageBox.information(self, "imgdb", f"Recounted {n} tag rows.")

    def switch_bottle(self):
        dlg = BottleDialog(self)
        if dlg.exec_() != QDialog.Accepted or not dlg.chosen:
            return
        try:
            new = Bottle(dlg.chosen)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self._adopt_bottle(new)

    def _library_root(self):
        dlg = LibraryRootDialog(self)
        dlg.exec_()

    def _repair_bottle_paths(self):
        fixed = repair_bottles_under()
        if not fixed:
            QMessageBox.information(
                self,
                "imgdb",
                "No stale absolute data=/images= paths found under "
                f"{library_root()}.",
            )
            return
        names = ", ".join(p.name for p in fixed)
        QMessageBox.information(
            self,
            "imgdb",
            f"Rewrote imgdb.ini to relative data=/images= for: {names}",
        )

    def _new_bottle(self):
        dlg = NewBottleDialog(template=self.bottle, parent=self)
        if dlg.exec_() != QDialog.Accepted or dlg.created is None:
            return
        created = dlg.created
        if (
            QMessageBox.question(
                self,
                "imgdb",
                f"Created {created.base.name}. Open it now?",
            )
            != QMessageBox.Yes
        ):
            created.close()
            return
        self._adopt_bottle(created)

    def _rename_bottle(self):
        dlg = RenameBottleDialog(current=self.bottle, parent=self)
        if dlg.exec_() != QDialog.Accepted or dlg.selected is None:
            return
        path = dlg.selected
        was_current = path.resolve() == self.bottle.base.resolve()
        if was_current:
            self.bottle.close()
        try:
            dest = rename_bottle(path, dlg.new_name)
        except Exception as exc:
            if was_current:
                try:
                    self.bottle = Bottle(path)
                    self.viewer.bottle = self.bottle
                except Exception:
                    pass
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        if was_current:
            try:
                self._adopt_bottle(Bottle(dest))
            except Exception as exc:
                QMessageBox.warning(self, "imgdb", str(exc))
            return
        QMessageBox.information(
            self, "imgdb", f"Renamed bottle to {dest.name}."
        )

    def _add_bottle_from_path(self):
        d = QFileDialog.getExistingDirectory(
            self, "Add bottle from path", str(library_root())
        )
        if not d:
            return
        try:
            path = add_bottle_from_path(Path(d))
            new = Bottle(path)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        if (
            QMessageBox.question(
                self,
                "imgdb",
                f"Registered {path}. Open it now?",
            )
            != QMessageBox.Yes
        ):
            new.close()
            return
        self._adopt_bottle(new)

    def _import(self):
        dlg = ImportDialog(self.bottle, user_id=self.user_id, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        self.run_search()
        result = dlg.result
        if result is not None and len(result.added) == 1:
            rec = get_image(self.bottle, result.added[0][1])
            if rec:
                self._open_image(rec)
                return
        if result is not None and result.skipped_dup and not result.added:
            rec = get_image(self.bottle, result.skipped_dup[0][1])
            if rec:
                self._open_image(rec)
                return
        self._keep_visible_image()

    def _adopt_bottle(self, new: Bottle) -> None:
        self.bottle.close()
        self.bottle = new
        self.viewer.bottle = new
        self.viewer._reload_ratings()
        self.setWindowTitle(f"imgdb — {new.base.name} ({self.user.name})")
        iid = first_image_id(new, self.user.show_ratings)
        rec = get_image(new, iid) if iid is not None else None
        self.viewer._show_rec(rec)
        self.run_search()
        self._show_image_view()

    def _install_search_shortcuts(self) -> None:
        # QListWidget eats Left/Right for icon move; shortcuts win instead.
        self._search_shortcuts: list[QShortcut] = []
        for key, slot in (
            (Qt.Key_Left, self._prior_page),
            (Qt.Key_Right, self._next_page),
        ):
            sc = QShortcut(QKeySequence(key), self.search_page)
            sc.setContext(Qt.WidgetWithChildrenShortcut)

            def _run(s=slot):
                if self.stack.currentWidget() is not self.search_page:
                    return
                w = QApplication.focusWidget()
                if isinstance(w, (QLineEdit, QTextEdit)):
                    return
                s()

            sc.activated.connect(_run)
            self._search_shortcuts.append(sc)

    def keyPressEvent(self, event):
        # Image-view nav lives on Viewer shortcuts; search arrows use shortcuts.
        super().keyPressEvent(event)

    def _show_image_view(self):
        if self.viewer.rec is None:
            iid = first_image_id(self.bottle, self.user.show_ratings)
            rec = get_image(self.bottle, iid) if iid is not None else None
            self.viewer._show_rec(rec)
        self.stack.setCurrentWidget(self.viewer)
        self.viewer.setFocus()
        QTimer.singleShot(0, self.viewer._apply_fit)

    def _show_search_view(self):
        self.stack.setCurrentWidget(self.search_page)
        self.search.setFocus()

    def _find_by_file(self) -> None:
        """Hash an existing file into the search box. Does not import it."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Find by file", str(session_browse_dir())
        )
        if not path:
            return
        remember_session_dir(path)
        src = Path(path)
        if not src.is_file():
            QMessageBox.warning(self, "imgdb", "Choose an existing file.")
            return
        try:
            digest = file_md5(src)
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.search.setText(f"md5:{digest}")
        self.run_search()

    def _search_help(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Search Help")
        dlg.resize(520, 560)
        layout = QVBoxLayout(dlg)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(SEARCH_HELP)
        mono = text.font()
        mono.setFamily("monospace")
        text.setFont(mono)
        layout.addWidget(text)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(dlg.reject)
        close.accepted.connect(dlg.accept)
        layout.addWidget(close)
        dlg.exec_()

    def _search_tag(self, name: str) -> None:
        self.search.setText(name)
        self.run_search()
        self._show_search_view()

    def _open_image(self, rec: dict) -> None:
        self.viewer._show_visible(rec)
        self._show_image_view()

    def _keep_visible_image(self) -> None:
        rec = self.viewer.rec
        if rec is not None and rating_allowed(self.user.show_ratings, rec.get("rating_id")):
            return
        self.viewer._first()

    def _user_settings(self) -> None:
        dlg = UserSettingsDialog(self.bottle, self.user, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        text = save_show_ratings(self.bottle, self.user.user_id, dlg.chosen_ids())
        self.user.show_ratings = text
        self.viewer.show_ratings = text
        self._keep_visible_image()
        self.run_search()

    def _query(self) -> None:
        QueryDialog(self.bottle, self).exec_()

    def run_search(self):
        q = self.search.text()
        self.hits = search_images(self.bottle, q, show_ratings=self.user.show_ratings)
        self._set_page(1)

    def _page_size(self) -> int:
        data = self.page_size_combo.currentData()
        return int(data) if data is not None else PAGE_SIZE

    def _page_size_changed(self, _index: int = 0) -> None:
        self.page_size = self._page_size()
        self._set_page(1)

    def _set_page(self, page: int) -> None:
        n = len(self.hits)
        size = self._page_size()
        self.page_size = size
        self.page = clamp_page(page, n, size)
        self.grid.clear()
        for rec in page_slice(self.hits, self.page, size):
            thumb = ensure_thumb(self.bottle, rec["hash"], rec["ext"])
            item = QListWidgetItem(f"#{rec['image_id']}\n{rec['filename']}")
            item.setData(Qt.UserRole, rec)
            if thumb:
                item.setIcon(QIcon(str(thumb)))
            self.grid.addItem(item)
        pages = page_count(n, size)
        self.page_edit.setText(str(self.page if pages else 1))
        self.status.setText(
            f"{n} hits — page {self.page} of {pages or 1} "
            f"({size}/page) — {self.bottle.db_path}"
        )
        self.info.setPlainText(
            f"bottle {self.bottle.base}\n"
            f"sqlite {self.bottle.db_path}\n"
            f"images {self.bottle.images_dir}\n"
        )

    def _prior_page(self):
        self._set_page(self.page - 1)

    def _next_page(self):
        self._set_page(self.page + 1)

    def _last_page(self):
        self._set_page(page_count(len(self.hits), self._page_size()))

    def _goto_page(self):
        try:
            p = int(self.page_edit.text().strip())
        except ValueError:
            return
        self._set_page(p)

    def add_file(self):
        self._import()

    def open_item(self, item: QListWidgetItem):
        rec = item.data(Qt.UserRole)
        if rec:
            self._open_image(rec)

    def _change_user(self):
        dlg = LoginDialog(self.bottle, self)
        if dlg.exec_() != QDialog.Accepted or dlg.user is None:
            return
        self.user = dlg.user
        self.user_id = self.user.user_id
        self.viewer.user_id = self.user_id
        self.viewer.show_ratings = self.user.show_ratings
        self.viewer.is_admin = self.user.is_admin
        self.viewer._reload_ratings()
        self.viewer.set_id_nav_visible(self.user.is_admin)
        self._sync_id_nav_action(self.user.is_admin)
        self._keep_visible_image()
        self.run_search()
        self.admin_menu.menuAction().setVisible(self.user.is_admin)
        self.setWindowTitle(
            f"imgdb — {self.bottle.base.name} ({self.user.name})"
        )
        if self.user.is_admin:
            self._show_image_view()
        else:
            self._show_search_view()


class UserSettingsDialog(QDialog):
    """Edit window for the logged-in user's rating visibility."""

    def __init__(self, bottle: Bottle, user: User, parent=None):
        super().__init__(parent)
        self.setWindowTitle("User Settings")
        self.resize(420, 360)
        layout = QVBoxLayout(self)

        head = QLabel(f"<b>{user.name}</b>")
        layout.addWidget(head)
        role = "Admin" if user.is_admin else "User"
        stored = user.show_ratings if user.show_ratings else "(blank — show everything)"
        if user.show_ratings == "-":
            stored = "(none — hide all rated images)"
        meta = QLabel(f"{role} · current show_ratings: {stored}")
        meta.setWordWrap(True)
        meta.setStyleSheet("color: gray;")
        layout.addWidget(meta)

        layout.addWidget(QLabel("Visible ratings"))
        hint = QLabel(
            "Check the ratings this account may see. "
            "Check all to show everything (saved as blank). "
            "Uncheck all to hide every rated image."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.boxes: list[QCheckBox] = []
        allowed = parse_show_ratings(user.show_ratings)
        rows = list_ratings(bottle)
        box_host = QWidget()
        box_l = QVBoxLayout(box_host)
        box_l.setContentsMargins(8, 4, 8, 4)
        if not rows:
            box_l.addWidget(QLabel("This bottle has no rows in ratings."))
        for rid, label in rows:
            box = QCheckBox(label)
            box.setChecked(allowed is None or rid in allowed)
            box.setProperty("rating_id", rid)
            self.boxes.append(box)
            box_l.addWidget(box)
        box_l.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(box_host)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen_ids(self) -> list[int]:
        return [int(box.property("rating_id")) for box in self.boxes if box.isChecked()]


class QueryDialog(QDialog):
    def __init__(self, bottle: Bottle, parent=None):
        super().__init__(parent)
        self.bottle = bottle
        self.setWindowTitle("Query")
        self.resize(860, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Click a table to load SELECT * FROM … and run it.")
        )
        split = QSplitter(Qt.Horizontal)
        self.tables = QListWidget()
        for name in list_tables(bottle):
            self.tables.addItem(name)
        self.tables.itemClicked.connect(self._load_table)
        split.addWidget(self.tables)
        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        self.sql = QTextEdit()
        self.sql.setPlaceholderText("SELECT * FROM images LIMIT 100")
        self.sql.setMaximumHeight(140)
        right_l.addWidget(self.sql)
        run = QPushButton("Run")
        run.clicked.connect(self._run)
        right_l.addWidget(run)
        self.grid = QTableWidget()
        self.grid.setEditTriggers(QTableWidget.NoEditTriggers)
        right_l.addWidget(self.grid, 1)
        self.status = QLabel()
        right_l.addWidget(self.status)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        layout.addWidget(split)

    def _load_table(self, item: QListWidgetItem) -> None:
        self.sql.setPlainText(default_select_sql(item.text()))
        self._run()

    def _run(self) -> None:
        try:
            result = run_sql(self.bottle, self.sql.toPlainText())
        except Exception as exc:
            QMessageBox.warning(self, "imgdb", str(exc))
            return
        self.grid.clear()
        self.grid.setColumnCount(len(result.columns))
        self.grid.setHorizontalHeaderLabels(result.columns)
        self.grid.setRowCount(len(result.rows))
        for r, row in enumerate(result.rows):
            for c, value in enumerate(row):
                self.grid.setItem(
                    r, c, QTableWidgetItem("" if value is None else str(value))
                )
        if result.changed:
            self.status.setText(f"{result.rowcount} rows changed")
        elif result.truncated:
            self.status.setText(
                f"{result.rowcount} rows shown (stopped at the display limit)"
            )
        else:
            self.status.setText(f"{result.rowcount} rows")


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
    login_dlg = LoginDialog(bottle)
    if login_dlg.exec_() != QDialog.Accepted or login_dlg.user is None:
        bottle.close()
        return 0
    win = Main(bottle, login_dlg.user)
    win.show()
    return app.exec_()
