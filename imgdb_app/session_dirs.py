"""Process-lifetime session prefs for dialogs.

- Browse directory: initial default ``$HOME``. After Import / Save / Add /
  Replace picks a path, later file dialogs open there.
- Transfer destination: last bottle path chosen in Transfer, reused when that
  bottle is still available (and is not the source).
"""

from __future__ import annotations

from pathlib import Path

_session_dir: Path | None = None
_session_transfer_dest: Path | None = None


def reset_session_dir() -> None:
    """Test helper: clear remembered browse directory and transfer dest."""
    global _session_dir, _session_transfer_dest
    _session_dir = None
    _session_transfer_dest = None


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
