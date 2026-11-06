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
