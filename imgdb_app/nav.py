"""Search pages (10 per page, like Lazarus) and image-id neighbors."""

from __future__ import annotations

from .auth import rating_sql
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


def _neighbor(
    bottle: Bottle,
    where: str,
    params: list,
    order: str,
    show_ratings: str | None,
) -> int | None:
    clause, rating_params = rating_sql(show_ratings)
    row = bottle.conn.execute(
        f"""
        SELECT i.image_id FROM images i
        WHERE {where}
        {clause}
        ORDER BY {order}
        LIMIT 1
        """,
        [*params, *rating_params],
    ).fetchone()
    return int(row[0]) if row else None


def first_image_id(bottle: Bottle, show_ratings: str | None = None) -> int | None:
    return _neighbor(bottle, "1=1", [], "i.image_id", show_ratings)


def last_image_id(bottle: Bottle, show_ratings: str | None = None) -> int | None:
    return _neighbor(bottle, "1=1", [], "i.image_id DESC", show_ratings)


def next_image_id(
    bottle: Bottle, current: int, show_ratings: str | None = None
) -> int | None:
    return _neighbor(
        bottle, "i.image_id > ?", [current], "i.image_id", show_ratings
    )


def prev_image_id(
    bottle: Bottle, current: int, show_ratings: str | None = None
) -> int | None:
    return _neighbor(
        bottle, "i.image_id < ?", [current], "i.image_id DESC", show_ratings
    )
