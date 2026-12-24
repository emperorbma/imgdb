"""Mass-import images from a folder tree; directory names become tags."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .bottle import Bottle
from .files import DuplicateHash, add_image
from .search import add_tags_to_image
from .thumbs import STILL, VIDEO

# Media we can ingest (same families as thumbs / viewer).
IMPORT_EXTS = STILL | VIDEO


def parse_skip_names(text: str) -> tuple[str, ...]:
    """Comma/space-separated directory names to drop from the tag path."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in text.replace(",", " ").split():
        name = raw.strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def _dir_parts(path: Path) -> list[str]:
    """Non-empty directory parts of an absolute path (skip filesystem root)."""
    return [p for p in path.resolve().parts if p and p not in ("/", "\\")]


def iter_import_files(source: Path) -> list[Path]:
    """Sorted media files under ``source`` (recursive)."""
    source = source.resolve()
    if not source.is_dir():
        raise NotADirectoryError(source)
    found: list[Path] = []
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        ext = "." + path.suffix.lstrip(".").lower()
        if ext in IMPORT_EXTS:
            found.append(path)
    return sorted(found)


def suggest_segment_checks(source: Path) -> list[tuple[str, bool]]:
    """Path tokens for the dialog checklist: ``(name, checked_by_default)``.

    The directory the caller gave stays the root. Its own path segments
    default off (masked). Every subdirectory name under that root is a tag
    token and defaults on. Sibling folders are all listed — the checklist
    is not rebuilt from the first or deepest child.
    :func:`segment_check_groups` splits the same tokens into path parts
    and subdirectory names for the dialog.
    """
    source = source.resolve()
    if not source.is_dir():
        raise NotADirectoryError(source)
    source_parts = _dir_parts(source)
    checks: list[tuple[str, bool]] = [(name, False) for name in source_parts]
    seen = {name.lower() for name in source_parts}
    for path in iter_import_files(source):
        try:
            rel = path.parent.relative_to(source)
        except ValueError:
            continue
        for part in rel.parts:
            if part in (".", ".."):
                continue
            key = part.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            checks.append((part, True))
    return checks


def segment_check_groups(
    source: Path,
) -> tuple[list[tuple[str, bool]], list[tuple[str, bool]]]:
    """Directory-path tokens, then subdirectory names.

    Same names and defaults as :func:`suggest_segment_checks`. The first
    list is the chosen folder's own path (each part unchecked). The second
    is every subdirectory name under that folder that is not already one
    of those path tokens (each checked). Concatenating the two lists is
    the checklist import already uses.
    """
    checks = suggest_segment_checks(source)
    n = len(_dir_parts(source))
    return checks[:n], checks[n:]


def path_tags(
    path: Path,
    tag_root: Path,
    skip_names: Iterable[str] = (),
) -> list[str]:
    """Directory names from ``tag_root`` to ``path``'s parent as tags.

    Everything above ``tag_root`` is masked out. Segment names in
    ``skip_names`` (case-insensitive) are also dropped — for folders under
    the tag root that still should not become tags.
    """
    path = path.resolve()
    root = tag_root.resolve()
    skip = {s.strip().lower() for s in skip_names if s and s.strip()}
    try:
        rel = path.parent.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"{path} is not under tag root {root}"
        ) from exc
    tags: list[str] = []
    seen: set[str] = set()
    for part in rel.parts:
        if part in (".", ".."):
            continue
        name = part.strip().lower()
        if not name or name in skip or name in seen:
            continue
        seen.add(name)
        tags.append(name)
    return tags


def tags_from_checklist(
    path: Path,
    source: Path,
    segment_checks: Iterable[tuple[str, bool]],
) -> list[str]:
    """Tags for ``path`` using a tokenized path checklist.

    Unchecked names are masked. Checked names that appear on ``source``
    itself are added to every file (optional prefix tags). Names under
    ``source`` that are not listed default to included.
    """
    source = source.resolve()
    checks = [(n.strip(), bool(c)) for n, c in segment_checks if n and n.strip()]
    checked = {n.lower() for n, c in checks if c}
    unchecked = {n.lower() for n, c in checks if not c}
    tags = path_tags(path, source, skip_names=unchecked)
    extras: list[str] = []
    seen = set(tags)
    for part in _dir_parts(source):
        name = part.lower()
        if name in checked and name not in seen:
            extras.append(name)
            seen.add(name)
    return extras + tags


@dataclass
class ImportItem:
    path: Path
    tags: list[str]
    include: bool = True


def _parse_extra_tags(extra_tags: Iterable[str] | str) -> list[str]:
    if isinstance(extra_tags, str):
        raw_parts = extra_tags.replace(",", " ").split()
    else:
        raw_parts = []
        for item in extra_tags:
            raw_parts.extend(str(item).replace(",", " ").split())
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_parts:
        name = raw.strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def _with_extra_tags(tags: list[str], extra_tags: Iterable[str] | str) -> list[str]:
    """Forced tags first, then path tags (deduped)."""
    extras = _parse_extra_tags(extra_tags)
    if not extras:
        return list(tags)
    seen = set(extras)
    return extras + [t for t in tags if t not in seen]


def _path_set(paths: Iterable[Path] | None) -> set[Path]:
    found: set[Path] = set()
    if paths is None:
        return found
    for raw in paths:
        path = Path(raw).expanduser()
        found.add(path)
        try:
            found.add(path.resolve())
        except OSError:
            pass
    return found


def plan_import(
    source: Path,
    *,
    tag_root: Path | None = None,
    skip_names: Iterable[str] = (),
    segment_checks: Iterable[tuple[str, bool]] | None = None,
    extra_tags: Iterable[str] | str = (),
    exclude_paths: Iterable[Path] | None = None,
) -> list[ImportItem]:
    """Preview: each file and the tags it would get (no bottle writes).

    ``exclude_paths`` stay in the preview with ``include=False`` so the
    caller can toggle them back on. ``source`` is the tag root unless
    ``tag_root`` is set; subdirectory names are tags, not a new root.
    """
    source = source.resolve()
    excluded = _path_set(exclude_paths)
    items: list[ImportItem] = []
    for path in iter_import_files(source):
        try:
            if segment_checks is not None:
                tags = tags_from_checklist(path, source, segment_checks)
            else:
                root = (tag_root if tag_root is not None else source).resolve()
                tags = path_tags(path, root, skip_names)
        except ValueError:
            continue
        try:
            ident = path.resolve()
        except OSError:
            ident = path
        items.append(
            ImportItem(
                path=path,
                tags=_with_extra_tags(tags, extra_tags),
                include=ident not in excluded and path not in excluded,
            )
        )
    return items


@dataclass
class ImportResult:
    added: list[tuple[Path, int, list[str]]] = field(default_factory=list)
    tagged_existing: list[tuple[Path, int, list[str]]] = field(default_factory=list)
    skipped_dup: list[tuple[Path, int]] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)
    deleted_inputs: list[Path] = field(default_factory=list)
    delete_errors: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def added_count(self) -> int:
        return len(self.added)

    @property
    def tagged_existing_count(self) -> int:
        return len(self.tagged_existing)


@dataclass
class DeleteInputsResult:
    deleted: list[Path] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def successful_input_paths(result: ImportResult) -> list[Path]:
    """Input files safe to remove after a successful import.

    Added files and existing rows that received tags are included. Skipped
    duplicates stay. A path that also recorded an error (tags failed after
    the copy, for example) stays.
    """
    failed: set[Path] = set()
    for path, _msg in result.errors:
        failed.add(path)
        try:
            failed.add(path.resolve())
        except OSError:
            pass
    out: list[Path] = []
    seen: set[Path] = set()
    rows: list[Path] = [path for path, _iid, _tags in result.added]
    rows.extend(path for path, _iid, _tags in result.tagged_existing)
    for path in rows:
        try:
            ident = path.resolve()
        except OSError:
            ident = path
        if path in failed or ident in failed or ident in seen:
            continue
        seen.add(ident)
        out.append(path)
    return out


def delete_imported_inputs(
    source: Path,
    paths: Iterable[Path],
    *,
    protect_roots: Iterable[Path] = (),
) -> DeleteInputsResult:
    """Unlink imported input files that sit under ``source``.

    Does not remove directories. Refuses anything outside ``source`` and
    anything inside ``protect_roots`` (the open bottle). A symlink under
    ``source`` is removed as the link; its target is not followed.
    """
    result = DeleteInputsResult()
    path_list = [Path(p) for p in paths]
    try:
        source_r = source.expanduser().resolve()
    except OSError as exc:
        for path in path_list:
            result.errors.append((path, str(exc)))
        return result
    protected: list[Path] = []
    for raw in protect_roots:
        root = Path(raw).expanduser()
        try:
            protected.append(root.resolve())
        except OSError:
            protected.append(root.absolute())
    if any(source_r == root or _is_inside(source_r, root) for root in protected):
        for path in path_list:
            result.errors.append(
                (path, "refusing to delete files inside a protected folder")
            )
        return result
    for path in path_list:
        try:
            parent = path.parent.resolve()
        except OSError as exc:
            result.errors.append((path, str(exc)))
            continue
        leaf = parent / path.name
        if not _is_inside(leaf, source_r):
            result.errors.append(
                (path, "refusing to delete a file outside the import folder")
            )
            continue
        if any(leaf == root or _is_inside(leaf, root) for root in protected):
            result.errors.append(
                (path, "refusing to delete a file inside a protected folder")
            )
            continue
        if not (leaf.is_symlink() or leaf.is_file()):
            result.errors.append((path, "not a file"))
            continue
        try:
            leaf.unlink()
        except OSError as exc:
            result.errors.append((path, str(exc)))
            continue
        result.deleted.append(leaf)
    return result


def _bottle_protect_roots(bottle: Bottle) -> list[Path]:
    return [bottle.base, bottle.data_dir, bottle.images_dir, bottle.thumbs_dir]


ProgressCb = Callable[[int, int, Path], None]


def import_folder(
    bottle: Bottle,
    source: Path,
    *,
    tag_root: Path | None = None,
    skip_names: Iterable[str] = (),
    segment_checks: Iterable[tuple[str, bool]] | None = None,
    extra_tags: Iterable[str] | str = (),
    exclude_paths: Iterable[Path] | None = None,
    delete_sources: bool = False,
    protect_roots: Iterable[Path] = (),
    user_id: int = 2,
    on_duplicate: str = "skip",
    progress: ProgressCb | None = None,
) -> ImportResult:
    """Copy media into the bottle and tag from directory names.

    Prefer ``segment_checks`` from the path-token checklist UI. Otherwise
    ``tag_root`` (default: ``source``) plus ``skip_names`` mask the path.
    ``source`` stays the root; subdirectory names are tags.

    ``extra_tags`` are forced onto every imported file (in addition to path
    tags). ``exclude_paths`` are left out of the import. ``on_duplicate``:
    ``skip`` leaves existing rows alone; ``tag`` merges path/extra tags onto
    the existing image_id for that hash.

    ``delete_sources`` defaults off. When set, input files that imported
    successfully are unlinked after the copy. The open bottle is always
    protected. The dialog leaves this off and asks before calling
    ``delete_imported_inputs`` itself.
    """
    if on_duplicate not in ("skip", "tag"):
        raise ValueError("on_duplicate must be 'skip' or 'tag'")
    items = [
        item
        for item in plan_import(
            source,
            tag_root=tag_root,
            skip_names=skip_names,
            segment_checks=segment_checks,
            extra_tags=extra_tags,
            exclude_paths=exclude_paths,
        )
        if item.include
    ]
    result = ImportResult()
    total = len(items)
    for i, item in enumerate(items, start=1):
        if progress is not None:
            progress(i, total, item.path)
        try:
            new_id = add_image(bottle, item.path, user_id=user_id)
        except DuplicateHash as dup:
            if on_duplicate == "tag":
                try:
                    applied = add_tags_to_image(bottle, dup.image_id, item.tags)
                except Exception as exc:
                    result.errors.append((item.path, str(exc)))
                    continue
                result.tagged_existing.append((item.path, dup.image_id, applied))
            else:
                result.skipped_dup.append((item.path, dup.image_id))
            continue
        except Exception as exc:
            result.errors.append((item.path, str(exc)))
            continue
        try:
            applied = add_tags_to_image(bottle, new_id, item.tags)
        except Exception as exc:
            result.errors.append(
                (item.path, f"added as {new_id} but tags failed: {exc}")
            )
            result.added.append((item.path, new_id, []))
            continue
        result.added.append((item.path, new_id, applied))
    if delete_sources:
        roots = _bottle_protect_roots(bottle)
        roots.extend(protect_roots)
        deleted = delete_imported_inputs(
            source,
            successful_input_paths(result),
            protect_roots=roots,
        )
        result.deleted_inputs = deleted.deleted
        result.delete_errors = deleted.errors
    return result


def import_one_file(
    bottle: Bottle,
    path: Path,
    *,
    tags: Iterable[str] | str = (),
    user_id: int = 2,
    on_duplicate: str = "skip",
) -> ImportResult:
    """Copy one media file into the bottle and apply ``tags``.

    ``on_duplicate`` matches folder import: ``skip`` leaves the existing
    row alone; ``tag`` merges ``tags`` onto that image. The original
    filename is stored unchanged.
    """
    if on_duplicate not in ("skip", "tag"):
        raise ValueError("on_duplicate must be 'skip' or 'tag'")
    path = Path(path).expanduser()
    result = ImportResult()
    names = _parse_extra_tags(tags)
    try:
        new_id = add_image(bottle, path, user_id=user_id)
    except DuplicateHash as dup:
        if on_duplicate == "tag":
            try:
                applied = add_tags_to_image(bottle, dup.image_id, names)
            except Exception as exc:
                result.errors.append((path, str(exc)))
                return result
            result.tagged_existing.append((path, dup.image_id, applied))
        else:
            result.skipped_dup.append((path, dup.image_id))
        return result
    except Exception as exc:
        result.errors.append((path, str(exc)))
        return result
    try:
        applied = add_tags_to_image(bottle, new_id, names)
    except Exception as exc:
        result.errors.append((path, f"added as {new_id} but tags failed: {exc}"))
        result.added.append((path, new_id, []))
        return result
    result.added.append((path, new_id, applied))
    return result
