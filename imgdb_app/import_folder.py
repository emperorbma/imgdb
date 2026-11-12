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


def sample_parent_for_checklist(source: Path) -> Path:
    """Parent dir used to build the segment checklist (deepest media file)."""
    source = source.resolve()
    files = iter_import_files(source)
    if files:
        # Prefer a deeper path so subfolder tokens show up in the checklist.
        return max(files, key=lambda p: len(p.parts)).parent.resolve()
    return source


def suggest_segment_checks(source: Path) -> list[tuple[str, bool]]:
    """Path tokens for the dialog checklist: ``(name, checked_by_default)``.

    Segments at or above ``source`` default off (masked). Segments under
    ``source`` (from a sample file path) default on (count as tags).
    """
    source = source.resolve()
    if not source.is_dir():
        raise NotADirectoryError(source)
    sample_parent = sample_parent_for_checklist(source)
    source_parts = _dir_parts(source)
    sample_parts = _dir_parts(sample_parent)
    checks: list[tuple[str, bool]] = []
    for i, name in enumerate(sample_parts):
        under_source = i >= len(source_parts)
        checks.append((name, under_source))
    if not checks:
        for name in source_parts:
            checks.append((name, False))
    return checks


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


def plan_import(
    source: Path,
    *,
    tag_root: Path | None = None,
    skip_names: Iterable[str] = (),
    segment_checks: Iterable[tuple[str, bool]] | None = None,
    extra_tags: Iterable[str] | str = (),
) -> list[ImportItem]:
    """Preview: each file and the tags it would get (no bottle writes)."""
    source = source.resolve()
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
        items.append(
            ImportItem(path=path, tags=_with_extra_tags(tags, extra_tags))
        )
    return items


@dataclass
class ImportResult:
    added: list[tuple[Path, int, list[str]]] = field(default_factory=list)
    tagged_existing: list[tuple[Path, int, list[str]]] = field(default_factory=list)
    skipped_dup: list[tuple[Path, int]] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def added_count(self) -> int:
        return len(self.added)

    @property
    def tagged_existing_count(self) -> int:
        return len(self.tagged_existing)


ProgressCb = Callable[[int, int, Path], None]


def import_folder(
    bottle: Bottle,
    source: Path,
    *,
    tag_root: Path | None = None,
    skip_names: Iterable[str] = (),
    segment_checks: Iterable[tuple[str, bool]] | None = None,
    extra_tags: Iterable[str] | str = (),
    user_id: int = 2,
    on_duplicate: str = "skip",
    progress: ProgressCb | None = None,
) -> ImportResult:
    """Copy media into the bottle and tag from directory names.

    Prefer ``segment_checks`` from the path-token checklist UI. Otherwise
    ``tag_root`` (default: ``source``) plus ``skip_names`` mask the path.

    ``extra_tags`` are forced onto every imported file (in addition to path
    tags). ``on_duplicate``: ``skip`` leaves existing rows alone; ``tag``
    merges path/extra tags onto the existing image_id for that hash.
    """
    if on_duplicate not in ("skip", "tag"):
        raise ValueError("on_duplicate must be 'skip' or 'tag'")
    items = plan_import(
        source,
        tag_root=tag_root,
        skip_names=skip_names,
        segment_checks=segment_checks,
        extra_tags=extra_tags,
    )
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
    return result
