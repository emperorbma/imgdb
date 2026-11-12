"""Process-lifetime last browse directory for file dialogs.

Initial default is ``$HOME``. After the user picks a file or folder in Import,
Save File, Add File, or Replace File, later dialogs in the same session open
there.
"""

from __future__ import annotations

from pathlib import Path

_session_dir: Path | None = None


def reset_session_dir() -> None:
    """Test helper: clear remembered directory."""
    global _session_dir
    _session_dir = None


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
