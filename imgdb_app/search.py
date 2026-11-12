"""Tag search in SQL, not nested Pascal round-trips."""

from __future__ import annotations

from typing import Iterable

from .auth import rating_sql
from .bottle import Bottle


def resolve_tag_ids(bottle: Bottle, tokens: Iterable[str]) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for raw in tokens:
        token = raw.strip().lower()
        if not token:
            continue
        row = bottle.conn.execute(
            "SELECT tag_id FROM tag_aliases WHERE lower(alias)=?", (token,)
        ).fetchone()
        if row is None:
            row = bottle.conn.execute(
                "SELECT tag_id FROM tags WHERE tag_name=?", (token,)
            ).fetchone()
        if row is None:
            continue
        tid = int(row[0])
        if tid not in seen:
            seen.add(tid)
            ids.append(tid)
    return ids


def search_images(
    bottle: Bottle,
    query: str,
    limit: int | None = None,
    show_ratings: str | None = None,
) -> list[dict]:
    tokens = query.replace(",", " ").split()
    tag_ids = resolve_tag_ids(bottle, tokens) if tokens else []
    if tokens and not tag_ids:
        return []
    rating_clause, rating_params = rating_sql(show_ratings)

    if tag_ids:
        placeholders = ",".join("?" * len(tag_ids))
        sql = f"""
            SELECT i.image_id, i.hash, i.ext, i.filename, i.width, i.height,
                   i.filesize, i.rating_id
            FROM images i
            WHERE i.image_id IN (
                SELECT it.image_id
                FROM image_tags it
                WHERE it.tag_id IN ({placeholders})
                GROUP BY it.image_id
                HAVING COUNT(DISTINCT it.tag_id) = ?
            )
            {rating_clause}
            ORDER BY i.image_id DESC
        """
        params: list = [*tag_ids, len(tag_ids), *rating_params]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = bottle.conn.execute(sql, params).fetchall()
    else:
        sql = f"""
            SELECT i.image_id, i.hash, i.ext, i.filename, i.width, i.height,
                   i.filesize, i.rating_id
            FROM images i
            WHERE 1=1
            {rating_clause}
            ORDER BY i.image_id DESC
        """
        if limit is not None:
            sql += " LIMIT ?"
            rows = bottle.conn.execute(sql, (*rating_params, limit)).fetchall()
        else:
            rows = bottle.conn.execute(sql, rating_params).fetchall()
    return [dict(r) for r in rows]


def tags_for_image(bottle: Bottle, image_id: int) -> list[tuple[int, str, str, str]]:
    rows = bottle.conn.execute(
        """
        SELECT c.category_id, c.display_singular, c.display_plural,
               t.tag_name, c.color
        FROM image_tags it
        JOIN tags t ON t.tag_id = it.tag_id
        LEFT JOIN tag_categories c ON c.category_id = t.category_id
        WHERE it.image_id = ?
        ORDER BY c.category_id, t.tag_name
        """,
        (image_id,),
    ).fetchall()
    return [
        (
            int(r["category_id"] or 0),
            r["display_singular"] or "Tag",
            r["display_plural"] or "Tags",
            r["tag_name"],
            r["color"] or "#888888",
        )
        for r in rows
    ]


def _default_category_id(_bottle: Bottle) -> int:
    """New tags start uncategorized (same as tag editor ``(none)``)."""
    return 0


def get_or_create_tag_id(bottle: Bottle, name: str) -> int:
    name = name.strip().lower()
    if not name:
        raise ValueError("empty tag")
    row = bottle.conn.execute(
        "SELECT tag_id FROM tag_aliases WHERE lower(alias)=?", (name,)
    ).fetchone()
    if row:
        return int(row[0])
    row = bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name=?", (name,)
    ).fetchone()
    if row:
        return int(row[0])
    cur = bottle.conn.execute(
        "INSERT INTO tags (tag_name, count, rating_id, category_id) VALUES (?, 0, 1, ?)",
        (name, _default_category_id(bottle)),
    )
    return int(cur.lastrowid)


def _tag_names_for_image(bottle: Bottle, image_id: int) -> list[str]:
    return [
        r["tag_name"]
        for r in bottle.conn.execute(
            """
            SELECT t.tag_name FROM image_tags it
            JOIN tags t ON t.tag_id = it.tag_id
            WHERE it.image_id = ?
            ORDER BY t.tag_name
            """,
            (image_id,),
        )
    ]


def _recount_tags(bottle: Bottle, tag_ids: set[int]) -> None:
    if not tag_ids:
        return
    placeholders = ",".join("?" * len(tag_ids))
    bottle.conn.execute(
        f"""
        UPDATE tags SET count = (
            SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
        )
        WHERE tag_id IN ({placeholders})
        """,
        list(tag_ids),
    )


def add_tags_to_image(
    bottle: Bottle, image_id: int, names: Iterable[str]
) -> list[str]:
    """Add tags by name without removing existing ones. Aliases resolved."""
    existing = {
        int(r[0])
        for r in bottle.conn.execute(
            "SELECT tag_id FROM image_tags WHERE image_id=?", (image_id,)
        )
    }
    touched = set(existing)
    for raw in names:
        name = raw.strip().lower()
        if not name:
            continue
        tid = get_or_create_tag_id(bottle, name)
        if tid in existing:
            continue
        bottle.conn.execute(
            "INSERT INTO image_tags (image_id, tag_id) VALUES (?, ?)",
            (image_id, tid),
        )
        existing.add(tid)
        touched.add(tid)
    _recount_tags(bottle, touched)
    bottle.conn.commit()
    return _tag_names_for_image(bottle, image_id)


def resolve_existing_tag_id(bottle: Bottle, name: str) -> int | None:
    """Resolve a canonical tag or alias to tag_id without creating rows."""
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


def remove_tag_from_image(
    bottle: Bottle, image_id: int, name: str
) -> list[str]:
    """Detach one tag (or alias target) from an image."""
    tid = resolve_existing_tag_id(bottle, name)
    if tid is None:
        raise ValueError(f"tag {name.strip().lower()!r} not found")
    bottle.conn.execute(
        "DELETE FROM image_tags WHERE image_id=? AND tag_id=?",
        (int(image_id), tid),
    )
    _recount_tags(bottle, {tid})
    bottle.conn.commit()
    return _tag_names_for_image(bottle, image_id)


def save_image_tags(bottle: Bottle, image_id: int, text: str) -> list[str]:
    """Replace tags on an image. Space/comma separated names; aliases resolved."""
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in text.replace(",", " ").split():
        t = raw.strip().lower()
        if not t or t in seen:
            continue
        seen.add(t)
        tokens.append(t)
    new_ids = [get_or_create_tag_id(bottle, t) for t in tokens]
    old = {
        int(r[0])
        for r in bottle.conn.execute(
            "SELECT tag_id FROM image_tags WHERE image_id=?", (image_id,)
        )
    }
    new_set = set(new_ids)
    bottle.conn.execute("DELETE FROM image_tags WHERE image_id=?", (image_id,))
    bottle.conn.executemany(
        "INSERT INTO image_tags (image_id, tag_id) VALUES (?, ?)",
        [(image_id, tid) for tid in new_ids],
    )
    _recount_tags(bottle, old | new_set)
    bottle.conn.commit()
    return _tag_names_for_image(bottle, image_id)
