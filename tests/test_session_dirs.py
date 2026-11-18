from pathlib import Path

from imgdb_app.files import export_suggested_path
from imgdb_app.session_dirs import (
    remember_session_dir,
    remember_session_transfer_dest,
    remember_session_transfer_options,
    reset_session_dir,
    session_browse_dir,
    session_transfer_dest,
    session_transfer_options,
)


def test_session_browse_starts_at_home_then_remembers(tmp_path: Path):
    reset_session_dir()
    assert session_browse_dir() == Path.home().resolve()
    folder = tmp_path / "photos"
    folder.mkdir()
    remember_session_dir(folder / "shot.png")  # file → parent
    assert session_browse_dir() == folder.resolve()
    other = tmp_path / "imports"
    other.mkdir()
    remember_session_dir(other)
    assert session_browse_dir() == other.resolve()
    reset_session_dir()
    assert session_browse_dir() == Path.home().resolve()


def test_export_suggested_path_uses_session_dir(tmp_path: Path):
    reset_session_dir()
    remember_session_dir(tmp_path)
    path = export_suggested_path(
        {"image_id": 1, "filename": "x", "ext": "png"}
    )
    assert path == tmp_path.resolve() / "x.png"
    reset_session_dir()


def test_session_transfer_dest_remembers_path(tmp_path: Path):
    reset_session_dir()
    assert session_transfer_dest() is None
    dest = tmp_path / "2d"
    dest.mkdir()
    remember_session_transfer_dest(dest)
    assert session_transfer_dest() == dest.resolve()
    reset_session_dir()
    assert session_transfer_dest() is None


def test_session_transfer_options_default_and_remember():
    reset_session_dir()
    assert session_transfer_options() == (False, False)
    remember_session_transfer_options(delete_source=True, generate_tags=True)
    assert session_transfer_options() == (True, True)
    remember_session_transfer_options(delete_source=False, generate_tags=True)
    assert session_transfer_options() == (False, True)
    reset_session_dir()
    assert session_transfer_options() == (False, False)
