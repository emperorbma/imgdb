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
