"""Copy or move an image between bottles, mapping tags by name."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .bottle import Bottle
from .files import DuplicateHash, find_hash, get_image


@dataclass
class MissingTags(Exception):
    names: list[str]

    def __str__(self) -> str:
        return "missing tags on destination: " + ", ".join(self.names)


@dataclass
class TransferPlan:
    image_id: int
    file_hash: str
    tag_names: list[str]
    missing: list[str]
    dest_duplicate_id: int | None = None


@dataclass
class TransferResult:
    dest_image_id: int
    deleted_source: bool
    created_tags: list[str] = field(default_factory=list)
    created_categories: list[str] = field(default_factory=list)


def _source_tag_rows(bottle: Bottle, image_id: int) -> list[dict]:
    rows = bottle.conn.execute(
        """
        SELECT t.tag_name, t.category_id,
               c.display_singular, c.display_plural, c.orig_id, c.color
        FROM image_tags it
        JOIN tags t ON t.tag_id = it.tag_id
        LEFT JOIN tag_categories c ON c.category_id = t.category_id
        WHERE it.image_id = ?
        ORDER BY t.tag_name
        """,
        (image_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _resolve_dest_tag_id(bottle: Bottle, name: str) -> int | None:
    name = name.strip().lower()
    if not name:
        return None
    row = bottle.conn.execute(
        "SELECT tag_id FROM tag_aliases WHERE lower(alias)=?", (name,)
    ).fetchone()
    if row:
        return int(row[0])
    row = bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name=?", (name,)
    ).fetchone()
    return int(row[0]) if row else None


def _ensure_dest_category(
    dest: Bottle, src_row: dict
) -> tuple[int, str | None]:
    """Match or create a dest category for ``src_row``. Return (id, created_label).

    Uncategorized source tags (``category_id`` 0 / no labels) stay 0.
    Matching prefers ``display_singular``, then ``orig_id`` (case-insensitive).
    """
    src_cid = int(src_row.get("category_id") or 0)
    singular = (src_row.get("display_singular") or "").strip()
    plural = (src_row.get("display_plural") or "").strip()
    orig = (src_row.get("orig_id") or "").strip()
    color = (src_row.get("color") or "").strip() or "#888888"
    if src_cid == 0 or (not singular and not orig):
        return 0, None
    if singular:
        row = dest.conn.execute(
            "SELECT category_id FROM tag_categories "
            "WHERE lower(display_singular)=lower(?)",
            (singular,),
        ).fetchone()
        if row:
            return int(row[0]), None
    if orig:
        row = dest.conn.execute(
            "SELECT category_id FROM tag_categories WHERE lower(orig_id)=lower(?)",
            (orig,),
        ).fetchone()
        if row:
            return int(row[0]), None
    label = singular or orig
    next_id = int(
        dest.conn.execute(
            "SELECT COALESCE(MAX(category_id), 0) + 1 FROM tag_categories"
        ).fetchone()[0]
    )
    dest.conn.execute(
        """
        INSERT INTO tag_categories (
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (
            next_id,
            label,
            plural or (label + "s" if label else ""),
            orig or None,
            color,
        ),
    )
    return next_id, label


def _ensure_dest_tag(
    dest: Bottle, src_row: dict
) -> tuple[int, bool, str | None]:
    """Return ``(tag_id, tag_created, created_category_label)``."""
    name = src_row["tag_name"].strip().lower()
    existing = _resolve_dest_tag_id(dest, name)
    if existing is not None:
        return existing, False, None
    category_id, created_cat = _ensure_dest_category(dest, src_row)
    cur = dest.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) VALUES (?, 0, 1, ?)",
        (name, category_id),
    )
    return int(cur.lastrowid), True, created_cat


def plan_transfer(
    source: Bottle, dest: Bottle, image_id: int
) -> TransferPlan:
    if source.base.resolve() == dest.base.resolve():
        raise ValueError("source and destination are the same bottle")
    rec = get_image(source, image_id)
    if rec is None:
        raise KeyError(f"image_id {image_id} not in source bottle")
    tag_rows = _source_tag_rows(source, image_id)
    names = [r["tag_name"] for r in tag_rows]
    missing = [
        r["tag_name"]
        for r in tag_rows
        if _resolve_dest_tag_id(dest, r["tag_name"]) is None
    ]
    return TransferPlan(
        image_id=image_id,
        file_hash=rec["hash"],
        tag_names=names,
        missing=missing,
        dest_duplicate_id=find_hash(dest, rec["hash"]),
    )


def delete_image(bottle: Bottle, image_id: int) -> None:
    """Remove catalog row, tag links, hashed file, and thumb."""
    rec = get_image(bottle, image_id)
    if rec is None:
        raise KeyError(f"image_id {image_id} not in bottle")
    tag_ids = [
        int(r[0])
        for r in bottle.conn.execute(
            "SELECT tag_id FROM image_tags WHERE image_id=?", (image_id,)
        )
    ]
    bottle.conn.execute("DELETE FROM image_tags WHERE image_id=?", (image_id,))
    bottle.conn.execute("DELETE FROM images WHERE image_id=?", (image_id,))
    if tag_ids:
        placeholders = ",".join("?" * len(tag_ids))
        bottle.conn.execute(
            f"""
            UPDATE tags SET count = (
                SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
            )
            WHERE tag_id IN ({placeholders})
            """,
            tag_ids,
        )
    bottle.conn.commit()
    path = bottle.file_for(rec["hash"])
    if path.is_file():
        path.unlink()
    thumb = bottle.thumb_for(rec["hash"])
    if thumb.is_file():
        thumb.unlink()


def transfer_image(
    source: Bottle,
    dest: Bottle,
    image_id: int,
    *,
    delete_source: bool = False,
    generate_tags: bool = False,
    user_id: int = 2,
) -> TransferResult:
    """Copy image (+ tags) into dest; optionally remove it from source.

    Without generate_tags, every source tag name must already resolve on dest
    (tag or alias). With generate_tags, missing names are created on dest,
    and missing tag categories are matched (singular/orig_id) or created.
    """
    plan = plan_transfer(source, dest, image_id)
    if plan.dest_duplicate_id is not None:
        raise DuplicateHash(plan.dest_duplicate_id, plan.file_hash)
    if plan.missing and not generate_tags:
        raise MissingTags(plan.missing)

    rec = get_image(source, image_id)
    assert rec is not None
    src_path = source.file_for(rec["hash"])
    if not src_path.is_file():
        raise FileNotFoundError(src_path)

    tag_rows = _source_tag_rows(source, image_id)
    dest_tag_ids: list[int] = []
    created: list[str] = []
    created_categories: list[str] = []
    for row in tag_rows:
        if generate_tags:
            tid, was_created, created_cat = _ensure_dest_tag(dest, row)
            if was_created:
                created.append(row["tag_name"])
            if created_cat and created_cat not in created_categories:
                created_categories.append(created_cat)
        else:
            tid = _resolve_dest_tag_id(dest, row["tag_name"])
            if tid is None:
                raise MissingTags([row["tag_name"]])
        if tid not in dest_tag_ids:
            dest_tag_ids.append(tid)

    dest_path = dest.file_for(rec["hash"])
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.resolve() != src_path.resolve():
        shutil.copy2(src_path, dest_path)

    posted = rec.get("posted") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rating_id = int(rec.get("rating_id") or 1)
    if rating_id == 0:
        rating_id = 1
    cur = dest.conn.execute(
        """
        INSERT INTO images (
            user_id, user_ip, filename, filesize, hash, ext,
            width, height, posted, locked, has_children, rating_id
        ) VALUES (?, '127.0.0.1', ?, ?, ?, ?, ?, ?, ?, 'N', 0, ?)
        """,
        (
            user_id,
            (rec.get("filename") or "image")[:64],
            int(rec.get("filesize") or dest_path.stat().st_size),
            rec["hash"],
            rec["ext"],
            int(rec.get("width") or 0),
            int(rec.get("height") or 0),
            posted,
            rating_id,
        ),
    )
    new_id = int(cur.lastrowid)
    if dest_tag_ids:
        dest.conn.executemany(
            "INSERT INTO image_tags (image_id, tag_id) VALUES (?, ?)",
            [(new_id, tid) for tid in dest_tag_ids],
        )
        placeholders = ",".join("?" * len(dest_tag_ids))
        dest.conn.execute(
            f"""
            UPDATE tags SET count = (
                SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
            )
            WHERE tag_id IN ({placeholders})
            """,
            dest_tag_ids,
        )
    dest.conn.commit()

    deleted = False
    if delete_source:
        delete_image(source, image_id)
        deleted = True

    return TransferResult(
        dest_image_id=new_id,
        deleted_source=deleted,
        created_tags=created,
        created_categories=created_categories,
    )

