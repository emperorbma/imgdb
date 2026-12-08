"""Backup, aliases, tag recount — old Admin menu."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .bottle import Bottle


def backup_path(bottle: Bottle) -> Path:
    return bottle.base / "backup" / "imgdb.sqlite"


def backup_database(bottle: Bottle, dest: Path | None = None) -> Path:
    dest = dest or backup_path(bottle)
    dest.parent.mkdir(parents=True, exist_ok=True)
    bottle.conn.commit()
    if dest.exists():
        dest.unlink()
    out = sqlite3.connect(str(dest))
    try:
        bottle.conn.backup(out)
        out.commit()
    finally:
        out.close()
    return dest


def recount_tags(bottle: Bottle) -> int:
    cur = bottle.conn.execute(
        """
        UPDATE tags SET count = (
            SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
        )
        """
    )
    bottle.conn.commit()
    return cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0


def list_aliases(bottle: Bottle) -> list[tuple[str, int, str]]:
    rows = bottle.conn.execute(
        """
        SELECT a.alias, a.tag_id, t.tag_name
        FROM tag_aliases a
        JOIN tags t ON t.tag_id = a.tag_id
        ORDER BY a.alias
        """
    ).fetchall()
    return [(r["alias"], int(r["tag_id"]), r["tag_name"]) for r in rows]


def upsert_alias(bottle: Bottle, alias: str, tag_name: str) -> int:
    alias = alias.strip().lower()
    name = tag_name.strip().lower()
    if not alias or not name:
        raise ValueError("alias and tag name required")
    row = bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name=?", (name,)
    ).fetchone()
    if row is None:
        raise ValueError(f"tag {name!r} not found")
    tag_id = int(row[0])
    bottle.conn.execute(
        "INSERT INTO tag_aliases(alias, tag_id) VALUES (?, ?) "
        "ON CONFLICT(alias) DO UPDATE SET tag_id=excluded.tag_id",
        (alias, tag_id),
    )
    bottle.conn.commit()
    return tag_id


def delete_alias(bottle: Bottle, alias: str) -> None:
    bottle.conn.execute(
        "DELETE FROM tag_aliases WHERE alias=?", (alias.strip().lower(),)
    )
    bottle.conn.commit()


def _tag_id_by_name(bottle: Bottle, name: str) -> int | None:
    row = bottle.conn.execute(
        "SELECT tag_id FROM tags WHERE tag_name=?", (name,)
    ).fetchone()
    return int(row[0]) if row else None


def _alias_target(bottle: Bottle, name: str) -> int | None:
    row = bottle.conn.execute(
        "SELECT tag_id FROM tag_aliases WHERE lower(alias)=?", (name,)
    ).fetchone()
    return int(row[0]) if row else None


def list_tag_categories(bottle: Bottle) -> list[dict]:
    """Categories for editors: id, labels, color, and tag counts."""
    rows = bottle.conn.execute(
        """
        SELECT c.category_id, c.display_singular, c.display_plural,
               c.orig_id, c.color,
               (
                 SELECT COUNT(*) FROM tags t
                 WHERE t.category_id = c.category_id
               ) AS tag_count
        FROM tag_categories c
        ORDER BY c.category_id
        """
    ).fetchall()
    return [
        {
            "category_id": int(r["category_id"]),
            "name": str(r["display_singular"] or r["orig_id"] or r["category_id"]),
            "singular": str(r["display_singular"] or ""),
            "plural": str(r["display_plural"] or ""),
            "orig_id": str(r["orig_id"] or ""),
            "color": str(r["color"] or ""),
            "tag_count": int(r["tag_count"] or 0),
        }
        for r in rows
    ]


def update_tag_category(
    bottle: Bottle,
    category_id: int,
    *,
    singular: str | None = None,
    plural: str | None = None,
    orig_id: str | None = None,
    color: str | None = None,
) -> dict:
    row = bottle.conn.execute(
        """
        SELECT category_id, display_singular, display_plural, orig_id, color
        FROM tag_categories WHERE category_id=?
        """,
        (int(category_id),),
    ).fetchone()
    if row is None:
        raise ValueError(f"category_id {category_id} not found")
    sing = (
        row["display_singular"]
        if singular is None
        else singular.strip()
    )
    plur = row["display_plural"] if plural is None else plural.strip()
    orig = row["orig_id"] if orig_id is None else (orig_id.strip() or None)
    col = row["color"] if color is None else (color.strip() or None)
    if not (sing or orig):
        raise ValueError("singular name or orig_id required")
    bottle.conn.execute(
        """
        UPDATE tag_categories
        SET display_singular=?, display_plural=?, orig_id=?, color=?
        WHERE category_id=?
        """,
        (sing, plur, orig, col, int(category_id)),
    )
    bottle.conn.commit()
    return {
        "category_id": int(category_id),
        "singular": str(sing or ""),
        "plural": str(plur or ""),
        "orig_id": str(orig or ""),
        "color": str(col or ""),
    }


def add_tag_category(
    bottle: Bottle,
    *,
    singular: str,
    plural: str = "",
    orig_id: str = "",
    color: str = "",
    category_id: int | None = None,
) -> dict:
    sing = singular.strip()
    plur = plural.strip()
    orig = orig_id.strip() or None
    col = color.strip() or None
    if not (sing or orig):
        raise ValueError("singular name or orig_id required")
    if category_id is None:
        row = bottle.conn.execute(
            "SELECT COALESCE(MAX(category_id), 0) + 1 FROM tag_categories"
        ).fetchone()
        category_id = int(row[0])
    else:
        category_id = int(category_id)
        if category_id == 0:
            raise ValueError("category_id 0 is reserved for uncategorized")
        exists = bottle.conn.execute(
            "SELECT 1 FROM tag_categories WHERE category_id=?", (category_id,)
        ).fetchone()
        if exists is not None:
            raise ValueError(f"category_id {category_id} already exists")
    bottle.conn.execute(
        """
        INSERT INTO tag_categories(
            category_id, display_singular, display_plural, orig_id, color
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (category_id, sing or orig, plur, orig, col),
    )
    bottle.conn.commit()
    return {
        "category_id": category_id,
        "singular": str(sing or orig or ""),
        "plural": plur,
        "orig_id": str(orig or ""),
        "color": str(col or ""),
    }


def delete_tag_category(bottle: Bottle, category_id: int) -> dict:
    """Remove a category; tags using it become uncategorized (0)."""
    cid = int(category_id)
    if cid == 0:
        raise ValueError("cannot delete uncategorized (0)")
    row = bottle.conn.execute(
        "SELECT 1 FROM tag_categories WHERE category_id=?", (cid,)
    ).fetchone()
    if row is None:
        raise ValueError(f"category_id {cid} not found")
    moved = bottle.conn.execute(
        "UPDATE tags SET category_id=0 WHERE category_id=?", (cid,)
    ).rowcount
    bottle.conn.execute(
        "DELETE FROM tag_categories WHERE category_id=?", (cid,)
    )
    bottle.conn.commit()
    return {
        "category_id": cid,
        "tags_cleared": int(moved or 0),
    }


def parse_tag_count_filter(text: str) -> int | None:
    """Blank shows every count. Otherwise an exact count, including 0.

    Raises ValueError when ``text`` is not a whole number.
    """
    raw = text.strip()
    if raw == "":
        return None
    sign = ""
    digits = raw
    if raw[0] in "+-":
        sign, digits = raw[0], raw[1:]
    if not digits.isdigit():
        raise ValueError("count filter must be a whole number")
    return int(sign + digits)


def list_tags(
    bottle: Bottle,
    query: str = "",
    *,
    count: int | None = None,
) -> list[dict]:
    """Tags with category labels and aliases.

    ``query`` matches a tag name or alias. ``count`` keeps only that exact
    count, including 0. ``None`` leaves every count in the list. Neither
    filter deletes tags.
    """
    q = query.strip().lower()
    sql = """
        SELECT t.tag_id, t.tag_name, t.count, t.category_id, t.rating_id,
               c.display_singular, c.color
        FROM tags t
        LEFT JOIN tag_categories c ON c.category_id = t.category_id
    """
    clauses: list[str] = []
    params: list = []
    if q:
        clauses.append(
            """(
                t.tag_name LIKE ?
                OR t.tag_id IN (
                    SELECT tag_id FROM tag_aliases WHERE lower(alias) LIKE ?
                )
            )"""
        )
        params.extend([f"%{q}%", f"%{q}%"])
    if count is not None:
        clauses.append("t.count = ?")
        params.append(int(count))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY t.tag_name"
    rows = bottle.conn.execute(sql, params).fetchall()
    alias_map: dict[int, list[str]] = {}
    for ar in bottle.conn.execute(
        "SELECT tag_id, alias FROM tag_aliases ORDER BY alias"
    ):
        alias_map.setdefault(int(ar["tag_id"]), []).append(str(ar["alias"]))
    return [
        {
            "tag_id": int(r["tag_id"]),
            "tag_name": str(r["tag_name"]),
            "count": int(r["count"] or 0),
            "category_id": int(r["category_id"] or 0),
            "rating_id": int(r["rating_id"] or 1),
            "category_name": str(
                r["display_singular"] or r["category_id"] or ""
            ),
            "color": str(r["color"] or ""),
            "aliases": list(alias_map.get(int(r["tag_id"]), [])),
        }
        for r in rows
    ]


def set_tag_category(bottle: Bottle, tag_id: int, category_id: int) -> None:
    """Set a tag's category. ``0`` clears the category (uncategorized)."""
    row = bottle.conn.execute(
        "SELECT 1 FROM tags WHERE tag_id=?", (int(tag_id),)
    ).fetchone()
    if row is None:
        raise ValueError(f"tag_id {tag_id} not found")
    cid = int(category_id)
    if cid != 0:
        cat = bottle.conn.execute(
            "SELECT 1 FROM tag_categories WHERE category_id=?", (cid,)
        ).fetchone()
        if cat is None:
            raise ValueError(f"category_id {cid} not found")
    bottle.conn.execute(
        "UPDATE tags SET category_id=? WHERE tag_id=?",
        (cid, int(tag_id)),
    )
    bottle.conn.commit()


def update_tag(
    bottle: Bottle,
    tag_id: int,
    *,
    name: str | None = None,
    category_id: int | None = None,
) -> dict:
    """Save tag editor fields. Renames via ``rename_tag`` when the name changes."""
    row = bottle.conn.execute(
        "SELECT tag_id, tag_name, category_id FROM tags WHERE tag_id=?",
        (int(tag_id),),
    ).fetchone()
    if row is None:
        raise ValueError(f"tag_id {tag_id} not found")
    old_name = str(row["tag_name"])
    result = {
        "tag_id": int(row["tag_id"]),
        "old_name": old_name,
        "new_name": old_name,
        "merged": False,
        "category_id": int(row["category_id"] or 0),
    }
    if name is not None:
        new = name.strip().lower()
        if new and new != old_name:
            renamed = rename_tag(bottle, old_name, new)
            result.update(
                {
                    "tag_id": renamed["tag_id"],
                    "new_name": renamed["new_name"],
                    "merged": renamed["merged"],
                }
            )
            tag_id = renamed["tag_id"]
    if category_id is not None:
        # After a merge, category applies to the surviving tag.
        alive = bottle.conn.execute(
            "SELECT 1 FROM tags WHERE tag_id=?", (int(tag_id),)
        ).fetchone()
        if alive is None:
            raise ValueError("tag was merged away; pick the survivor to set category")
        set_tag_category(bottle, int(tag_id), int(category_id))
        result["category_id"] = int(category_id)
    else:
        row2 = bottle.conn.execute(
            "SELECT category_id FROM tags WHERE tag_id=?", (int(tag_id),)
        ).fetchone()
        if row2 is not None:
            result["category_id"] = int(row2["category_id"] or 0)
    return result


def delete_tag(bottle: Bottle, tag_id: int) -> dict:
    """Remove a tag row, its aliases, and its image_tags links."""
    tid = int(tag_id)
    row = bottle.conn.execute(
        "SELECT tag_id, tag_name FROM tags WHERE tag_id=?", (tid,)
    ).fetchone()
    if row is None:
        raise ValueError(f"tag_id {tid} not found")
    aliases = bottle.conn.execute(
        "DELETE FROM tag_aliases WHERE tag_id=?", (tid,)
    ).rowcount
    links = bottle.conn.execute(
        "DELETE FROM image_tags WHERE tag_id=?", (tid,)
    ).rowcount
    bottle.conn.execute("DELETE FROM tags WHERE tag_id=?", (tid,))
    bottle.conn.commit()
    return {
        "tag_id": tid,
        "tag_name": str(row["tag_name"]),
        "aliases_removed": int(aliases or 0),
        "links_removed": int(links or 0),
    }


def list_ratings_detail(bottle: Bottle) -> list[dict]:
    """Ratings rows with how many images currently use each id."""
    rows = bottle.conn.execute(
        """
        SELECT r.rating_id, r.orig_code, r.description,
               (
                 SELECT COUNT(*) FROM images i
                 WHERE CASE WHEN i.rating_id IS NULL OR i.rating_id = 0
                            THEN 1 ELSE i.rating_id END = r.rating_id
               ) AS image_count
        FROM ratings r
        ORDER BY r.rating_id
        """
    ).fetchall()
    return [
        {
            "rating_id": int(r["rating_id"]),
            "orig_code": str(r["orig_code"] or ""),
            "description": str(r["description"] or ""),
            "image_count": int(r["image_count"] or 0),
        }
        for r in rows
    ]


def update_rating(
    bottle: Bottle,
    rating_id: int,
    *,
    description: str | None = None,
    orig_code: str | None = None,
) -> dict:
    row = bottle.conn.execute(
        "SELECT rating_id, orig_code, description FROM ratings WHERE rating_id=?",
        (int(rating_id),),
    ).fetchone()
    if row is None:
        raise ValueError(f"rating_id {rating_id} not found")
    code = row["orig_code"] if orig_code is None else (orig_code.strip()[:1] or None)
    desc = (
        row["description"]
        if description is None
        else description.strip()
    )
    bottle.conn.execute(
        "UPDATE ratings SET orig_code=?, description=? WHERE rating_id=?",
        (code, desc, int(rating_id)),
    )
    bottle.conn.commit()
    return {
        "rating_id": int(rating_id),
        "orig_code": str(code or ""),
        "description": str(desc or ""),
    }


def add_rating(
    bottle: Bottle,
    *,
    description: str,
    orig_code: str = "",
    rating_id: int | None = None,
) -> dict:
    desc = description.strip()
    if not desc:
        raise ValueError("description required")
    code = (orig_code or "").strip()[:1] or None
    if rating_id is None:
        row = bottle.conn.execute(
            "SELECT COALESCE(MAX(rating_id), 0) + 1 FROM ratings"
        ).fetchone()
        rating_id = int(row[0])
    else:
        rating_id = int(rating_id)
        exists = bottle.conn.execute(
            "SELECT 1 FROM ratings WHERE rating_id=?", (rating_id,)
        ).fetchone()
        if exists is not None:
            raise ValueError(f"rating_id {rating_id} already exists")
    bottle.conn.execute(
        "INSERT INTO ratings(rating_id, orig_code, description) VALUES (?, ?, ?)",
        (rating_id, code, desc),
    )
    bottle.conn.commit()
    return {
        "rating_id": rating_id,
        "orig_code": str(code or ""),
        "description": desc,
    }


def delete_rating(
    bottle: Bottle, rating_id: int, *, reassign_to: int = 1
) -> dict:
    """Remove a ratings row; images using it are reassigned."""
    rid = int(rating_id)
    if rid == int(reassign_to):
        raise ValueError("cannot delete a rating into itself")
    row = bottle.conn.execute(
        "SELECT 1 FROM ratings WHERE rating_id=?", (rid,)
    ).fetchone()
    if row is None:
        raise ValueError(f"rating_id {rid} not found")
    target = bottle.conn.execute(
        "SELECT 1 FROM ratings WHERE rating_id=?", (int(reassign_to),)
    ).fetchone()
    if target is None:
        raise ValueError(f"reassign rating_id {reassign_to} not found")
    # Treat legacy 0 as unrated (1) when matching the deleted id.
    moved = bottle.conn.execute(
        """
        UPDATE images SET rating_id=?
        WHERE CASE WHEN rating_id IS NULL OR rating_id = 0
                   THEN 1 ELSE rating_id END = ?
        """,
        (int(reassign_to), rid),
    ).rowcount
    bottle.conn.execute(
        "UPDATE tags SET rating_id=? WHERE rating_id=?",
        (int(reassign_to), rid),
    )
    bottle.conn.execute("DELETE FROM ratings WHERE rating_id=?", (rid,))
    bottle.conn.commit()
    return {
        "rating_id": rid,
        "reassign_to": int(reassign_to),
        "images_moved": int(moved or 0),
    }


def list_user_classes(bottle: Bottle) -> list[dict]:
    rows = bottle.conn.execute(
        """
        SELECT user_class_id, user_class_name, is_admin, is_anonymous
        FROM user_classes
        ORDER BY user_class_id
        """
    ).fetchall()
    return [
        {
            "user_class_id": int(r["user_class_id"]),
            "name": str(r["user_class_name"]),
            "is_admin": (r["is_admin"] or "N").upper() == "Y",
            "is_anonymous": (r["is_anonymous"] or "N").upper() == "Y",
        }
        for r in rows
    ]


def list_users(bottle: Bottle) -> list[dict]:
    rows = bottle.conn.execute(
        """
        SELECT u.user_id, u.user_name, u.password, u.user_class_id,
               u.show_ratings, u.user_email,
               c.user_class_name, c.is_admin, c.is_anonymous
        FROM users u
        LEFT JOIN user_classes c ON c.user_class_id = u.user_class_id
        ORDER BY u.user_id
        """
    ).fetchall()
    return [
        {
            "user_id": int(r["user_id"]),
            "user_name": str(r["user_name"]),
            "password": str(r["password"] or ""),
            "user_class_id": int(r["user_class_id"] or 0),
            "class_name": str(r["user_class_name"] or ""),
            "is_admin": (r["is_admin"] or "N").upper() == "Y",
            "is_anonymous": (r["is_anonymous"] or "N").upper() == "Y",
            "show_ratings": str(r["show_ratings"] if r["show_ratings"] is not None else ""),
            "user_email": str(r["user_email"] or ""),
        }
        for r in rows
    ]


def create_user(
    bottle: Bottle,
    name: str,
    *,
    password: str = "",
    user_class_id: int = 3,
    show_ratings: str = "1;2;3",
) -> dict:
    uname = name.strip()
    if not uname:
        raise ValueError("user name required")
    exists = bottle.conn.execute(
        "SELECT 1 FROM users WHERE user_name=?", (uname,)
    ).fetchone()
    if exists is not None:
        raise ValueError(f"user {uname!r} already exists")
    cls = bottle.conn.execute(
        "SELECT 1 FROM user_classes WHERE user_class_id=?",
        (int(user_class_id),),
    ).fetchone()
    if cls is None:
        raise ValueError(f"user_class_id {user_class_id} not found")
    cur = bottle.conn.execute(
        """
        INSERT INTO users(user_name, password, user_class_id, show_ratings)
        VALUES (?, ?, ?, ?)
        """,
        (uname, password or "", int(user_class_id), show_ratings),
    )
    bottle.conn.commit()
    return {
        "user_id": int(cur.lastrowid),
        "user_name": uname,
        "user_class_id": int(user_class_id),
        "show_ratings": show_ratings,
    }


def update_user(
    bottle: Bottle,
    user_id: int,
    *,
    name: str | None = None,
    password: str | None = None,
    user_class_id: int | None = None,
    show_ratings: str | None = None,
) -> dict:
    row = bottle.conn.execute(
        """
        SELECT user_id, user_name, password, user_class_id, show_ratings
        FROM users WHERE user_id=?
        """,
        (int(user_id),),
    ).fetchone()
    if row is None:
        raise ValueError(f"user_id {user_id} not found")
    uname = row["user_name"] if name is None else name.strip()
    if not uname:
        raise ValueError("user name required")
    if uname != row["user_name"]:
        clash = bottle.conn.execute(
            "SELECT 1 FROM users WHERE user_name=? AND user_id<>?",
            (uname, int(user_id)),
        ).fetchone()
        if clash is not None:
            raise ValueError(f"user {uname!r} already exists")
    pwd = row["password"] if password is None else password
    class_id = int(row["user_class_id"] or 0)
    if user_class_id is not None:
        class_id = int(user_class_id)
        cls = bottle.conn.execute(
            "SELECT 1 FROM user_classes WHERE user_class_id=?", (class_id,)
        ).fetchone()
        if cls is None:
            raise ValueError(f"user_class_id {class_id} not found")
    ratings = (
        row["show_ratings"] if show_ratings is None else show_ratings
    )
    bottle.conn.execute(
        """
        UPDATE users
        SET user_name=?, password=?, user_class_id=?, show_ratings=?
        WHERE user_id=?
        """,
        (uname, pwd or "", class_id, ratings, int(user_id)),
    )
    bottle.conn.commit()
    return {
        "user_id": int(user_id),
        "user_name": uname,
        "user_class_id": class_id,
        "show_ratings": str(ratings if ratings is not None else ""),
    }


def rename_tag(bottle: Bottle, old_name: str, new_name: str) -> dict:
    """Rename a tag, or merge into an existing tag / alias target.

    Returns ``{"tag_id", "old_name", "new_name", "merged"}``.
    """
    old = old_name.strip().lower()
    new = new_name.strip().lower()
    if not old or not new:
        raise ValueError("old and new tag names required")
    if old == new:
        tid = _tag_id_by_name(bottle, old)
        if tid is None:
            raise ValueError(f"tag {old!r} not found")
        return {
            "tag_id": tid,
            "old_name": old,
            "new_name": new,
            "merged": False,
        }

    old_id = _tag_id_by_name(bottle, old)
    if old_id is None:
        raise ValueError(f"tag {old!r} not found")

    new_id = _tag_id_by_name(bottle, new)
    if new_id is None:
        alias_tid = _alias_target(bottle, new)
        if alias_tid is not None:
            if alias_tid == old_id:
                # Alias already points here — just rename the canonical row.
                bottle.conn.execute(
                    "UPDATE tags SET tag_name=? WHERE tag_id=?", (new, old_id)
                )
                bottle.conn.execute(
                    "DELETE FROM tag_aliases WHERE lower(alias)=?", (new,)
                )
                bottle.conn.commit()
                return {
                    "tag_id": old_id,
                    "old_name": old,
                    "new_name": new,
                    "merged": False,
                }
            new_id = alias_tid

    if new_id is None:
        bottle.conn.execute(
            "UPDATE tags SET tag_name=? WHERE tag_id=?", (new, old_id)
        )
        # Drop a redundant alias that matched the new canonical name.
        bottle.conn.execute(
            "DELETE FROM tag_aliases WHERE lower(alias)=? AND tag_id=?",
            (new, old_id),
        )
        bottle.conn.commit()
        return {
            "tag_id": old_id,
            "old_name": old,
            "new_name": new,
            "merged": False,
        }

    if new_id == old_id:
        return {
            "tag_id": old_id,
            "old_name": old,
            "new_name": new,
            "merged": False,
        }

    # Merge old_id → new_id: move memberships, retarget aliases, drop old row.
    bottle.conn.execute(
        """
        INSERT OR IGNORE INTO image_tags(image_id, tag_id)
        SELECT image_id, ? FROM image_tags WHERE tag_id=?
        """,
        (new_id, old_id),
    )
    bottle.conn.execute("DELETE FROM image_tags WHERE tag_id=?", (old_id,))
    bottle.conn.execute(
        "UPDATE tag_aliases SET tag_id=? WHERE tag_id=?", (new_id, old_id)
    )
    # Avoid duplicate alias rows that now collide on the new name.
    bottle.conn.execute(
        "DELETE FROM tag_aliases WHERE lower(alias)=? AND tag_id=?",
        (new, new_id),
    )
    bottle.conn.execute("DELETE FROM tags WHERE tag_id=?", (old_id,))
    bottle.conn.execute(
        """
        UPDATE tags SET count = (
            SELECT COUNT(*) FROM image_tags WHERE tag_id = tags.tag_id
        )
        WHERE tag_id=?
        """,
        (new_id,),
    )
    bottle.conn.commit()
    return {
        "tag_id": new_id,
        "old_name": old,
        "new_name": new,
        "merged": True,
    }
