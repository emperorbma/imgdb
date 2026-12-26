"""Process-lifetime session prefs for dialogs.

- Browse directory: initial default ``$HOME``. After Import / Save / Add /
  Replace / Find by file picks a path, later file dialogs open there.
- Transfer: last destination bottle plus delete/generate checkbox states from
  a successful Transfer, reused the next time the dialog opens.
- Import: last mode plus shared duplicate-tag and delete-input checkbox
  states, reused the next time the Add File dialog opens.
"""

from __future__ import annotations

from pathlib import Path

_IMPORT_MODES = ("file", "folder", "filename")

_session_dir: Path | None = None
_session_transfer_dest: Path | None = None
_session_transfer_delete: bool | None = None
_session_transfer_generate: bool | None = None
_session_import_mode: str | None = None
_session_import_dup: bool | None = None
_session_import_delete: bool | None = None


def reset_session_dir() -> None:
    """Test helper: clear remembered browse directory, transfer, and import prefs."""
    global _session_dir, _session_transfer_dest
    global _session_transfer_delete, _session_transfer_generate
    global _session_import_mode, _session_import_dup, _session_import_delete
    _session_dir = None
    _session_transfer_dest = None
    _session_transfer_delete = None
    _session_transfer_generate = None
    _session_import_mode = None
    _session_import_dup = None
    _session_import_delete = None


def session_browse_dir(*, fallback: Path | None = None) -> Path:
    """Directory to open in the next file dialog."""
    if _session_dir is not None and _session_dir.is_dir():
        return _session_dir
    base = Path.home() if fallback is None else Path(fallback)
    return base.expanduser().resolve()


def remember_session_dir(path: Path | str | None) -> None:
    """Remember a chosen file's parent or a chosen directory for this session."""
    global _session_dir
    if path is None:
        return
    raw = str(path).strip()
    if not raw:
        return
    p = Path(raw).expanduser()
    try:
        p = p.resolve()
    except OSError:
        p = p.absolute()
    if p.is_dir():
        _session_dir = p
        return
    # Existing file, or a not-yet-written Save path: use the parent folder.
    parent = p.parent
    if parent.is_dir():
        _session_dir = parent


def session_transfer_dest() -> Path | None:
    """Last Transfer destination bottle path for this process, if any."""
    if _session_transfer_dest is None:
        return None
    try:
        return _session_transfer_dest.resolve()
    except OSError:
        return _session_transfer_dest.absolute()


def remember_session_transfer_dest(path: Path | str | None) -> None:
    """Remember the Transfer destination bottle for later dialogs this session."""
    global _session_transfer_dest
    if path is None:
        return
    raw = str(path).strip()
    if not raw:
        return
    p = Path(raw).expanduser()
    try:
        p = p.resolve()
    except OSError:
        p = p.absolute()
    _session_transfer_dest = p


def session_transfer_options() -> tuple[bool, bool]:
    """Last Transfer checkbox states: ``(delete_source, generate_tags)``.

    Defaults to ``(False, False)`` until a successful transfer remembers them.
    """
    return (
        bool(_session_transfer_delete) if _session_transfer_delete is not None else False,
        bool(_session_transfer_generate)
        if _session_transfer_generate is not None
        else False,
    )


def remember_session_transfer_options(
    *, delete_source: bool, generate_tags: bool
) -> None:
    """Remember Transfer delete/generate checkboxes for this session."""
    global _session_transfer_delete, _session_transfer_generate
    _session_transfer_delete = bool(delete_source)
    _session_transfer_generate = bool(generate_tags)


def session_import_prefs() -> tuple[str, bool, bool]:
    """Last import dialog choices: ``(mode, tag_duplicate, delete_inputs)``.

    Mode defaults to ``file``. Both checkboxes default to off until the
    dialog remembers a later choice.
    """
    mode = (
        _session_import_mode
        if _session_import_mode in _IMPORT_MODES
        else "file"
    )
    return (
        mode,
        bool(_session_import_dup) if _session_import_dup is not None else False,
        bool(_session_import_delete)
        if _session_import_delete is not None
        else False,
    )


def remember_session_import(
    *, mode: str, tag_duplicate: bool, delete_inputs: bool
) -> None:
    """Remember the import mode and shared checkboxes for this session."""
    global _session_import_mode, _session_import_dup, _session_import_delete
    if mode in _IMPORT_MODES:
        _session_import_mode = mode
    _session_import_dup = bool(tag_duplicate)
    _session_import_delete = bool(delete_inputs)
