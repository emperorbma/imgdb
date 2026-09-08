"""Search pages (10 per page, like Lazarus) and image-id neighbors."""

from __future__ import annotations

from .bottle import Bottle

PAGE_SIZE = 10


def page_count(n: int, size: int = PAGE_SIZE) -> int:
    if n <= 0:
        return 0
    return (n + size - 1) // size


def clamp_page(page: int, n: int, size: int = PAGE_SIZE) -> int:
    pages = page_count(n, size)
    if pages <= 0:
        return 1
    return max(1, min(page, pages))


def page_slice(items: list, page: int, size: int = PAGE_SIZE) -> list:
    page = clamp_page(page, len(items), size)
    start = (page - 1) * size
    return items[start : start + size]


def first_image_id(bottle: Bottle) -> int | None:
    row = bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id LIMIT 1"
    ).fetchone()
    return int(row[0]) if row else None


def last_image_id(bottle: Bottle) -> int | None:
    row = bottle.conn.execute(
        "SELECT image_id FROM images ORDER BY image_id DESC LIMIT 1"
    ).fetchone()
    return int(row[0]) if row else None


def next_image_id(bottle: Bottle, current: int) -> int | None:
    row = bottle.conn.execute(
        "SELECT image_id FROM images WHERE image_id > ? ORDER BY image_id LIMIT 1",
        (current,),
    ).fetchone()
    return int(row[0]) if row else None


def prev_image_id(bottle: Bottle, current: int) -> int | None:
    row = bottle.conn.execute(
        "SELECT image_id FROM images WHERE image_id < ? ORDER BY image_id DESC LIMIT 1",
        (current,),
    ).fetchone()
    return int(row[0]) if row else None
