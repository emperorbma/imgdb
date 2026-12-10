"""Tag and meta search (yande.re-style cheatsheet subset)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from .auth import rating_sql
from .bottle import Bottle

SEARCH_HELP = """\
Search cheatsheet (yande.re-style subset)

Tags
  tag1 tag2          AND — images with both tags
  -tag1              NOT — exclude images with tag1
  ~tag1 ~tag2        OR  — images with tag1 or tag2
  tag*  *girl*       wildcard (* → any characters)

Meta
  user:Name          uploader (users.user_name)
  md5:HASH           file hash (prefix or full)
  rating:safe        by rating description or code (s/q/e/x/u)
  -rating:explicit   exclude a rating
  id:100             exact image id
  id:100..  id:>=100 id greater or equal
  id:..100  id:<=100 id less or equal
  id:>100  id:<100   strict inequalities
  id:100..200        inclusive range
  width:… height:…   same range syntax (pixels)
  mpixels:2.5..      megapixels (width*height/1e6)
  ratio:16:9         approximate aspect ratio (±5%)
  ext:png            file extension
  source:http…       source starts with…
  parent:none        no parent_id
  parent:123         parent is 123 (includes id 123)
  order:id           ascending id (default: id_desc)
  order:id_desc
  order:mpixels  order:mpixels_asc
  order:landscape    wider images first
  order:portrait     taller images first
  order:filesize  order:filesize_asc

Empty query = recent images (by id descending).
User Settings still filter which ratings you can see.
"""


_RANGE_RE = re.compile(
    r"^(?:"
    r"(?P<ge>>=)(?P<gev>-?\d+(?:\.\d+)?)"
    r"|(?P<le><=)(?P<lev>-?\d+(?:\.\d+)?)"
    r"|(?P<gt>>)(?P<gtv>-?\d+(?:\.\d+)?)"
    r"|(?P<lt><)(?P<ltv>-?\d+(?:\.\d+)?)"
    r"|(?P<a>-?\d+(?:\.\d+)?)\.\.(?P<b>-?\d+(?:\.\d+)?)"
    r"|(?P<from>-?\d+(?:\.\d+)?)\.\."
    r"|\.\.(?P<to>-?\d+(?:\.\d+)?)"
    r"|(?P<eq>-?\d+(?:\.\d+)?)"
    r")$"
)


@dataclass
class _ParsedQuery:
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    or_tags: list[str] = field(default_factory=list)
    wild_include: list[str] = field(default_factory=list)
    wild_exclude: list[str] = field(default_factory=list)
    clauses: list[str] = field(default_factory=list)
    params: list = field(default_factory=list)
    order_sql: str = "i.image_id DESC"
    empty: bool = True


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


def _resolve_tag_ids_like(bottle: Bottle, pattern: str) -> list[int]:
    """Match tag names / aliases with * wildcards."""
    like = pattern.strip().lower().replace("*", "%")
    if not like or like == "%":
        return []
    rows = bottle.conn.execute(
        """
        SELECT tag_id FROM tags WHERE lower(tag_name) LIKE ?
        UNION
        SELECT tag_id FROM tag_aliases WHERE lower(alias) LIKE ?
        """,
        (like, like),
    ).fetchall()
    return [int(r[0]) for r in rows]


def _parse_number(raw: str) -> float | int:
    if "." in raw:
        return float(raw)
    return int(raw)


def parse_range_sql(column: str, value: str) -> tuple[str, list] | None:
    """Turn id:/width:-style values into ``(sql, params)`` for ``column``."""
    m = _RANGE_RE.match(value.strip())
    if not m:
        return None
    if m.group("ge"):
        return f"{column} >= ?", [_parse_number(m.group("gev"))]
    if m.group("le"):
        return f"{column} <= ?", [_parse_number(m.group("lev"))]
    if m.group("gt"):
        return f"{column} > ?", [_parse_number(m.group("gtv"))]
    if m.group("lt"):
        return f"{column} < ?", [_parse_number(m.group("ltv"))]
    if m.group("a") is not None and m.group("b") is not None:
        return f"{column} BETWEEN ? AND ?", [
            _parse_number(m.group("a")),
            _parse_number(m.group("b")),
        ]
    if m.group("from") is not None:
        return f"{column} >= ?", [_parse_number(m.group("from"))]
    if m.group("to") is not None:
        return f"{column} <= ?", [_parse_number(m.group("to"))]
    if m.group("eq") is not None:
        return f"{column} = ?", [_parse_number(m.group("eq"))]
    return None


def _rating_ids_matching(bottle: Bottle, token: str) -> list[int]:
    token = token.strip().lower()
    if not token:
        return []
    if token.isdigit():
        return [int(token)]
    rows = bottle.conn.execute(
        """
        SELECT rating_id, orig_code, description FROM ratings
        """
    ).fetchall()
    out: list[int] = []
    for row in rows:
        code = (row["orig_code"] or "").strip().lower()
        desc = (row["description"] or "").strip().lower()
        rid = int(row["rating_id"])
        if token == code or token == desc or token == str(rid):
            out.append(rid)
        elif len(token) > 1 and (
            desc.startswith(token) or token.startswith(desc)
        ):
            out.append(rid)
    return out


def _order_sql(value: str) -> str | None:
    key = value.strip().lower()
    mapping = {
        "id": "i.image_id ASC",
        "id_asc": "i.image_id ASC",
        "id_desc": "i.image_id DESC",
        "mpixels": "(i.width * i.height) DESC",
        "mpixels_asc": "(i.width * i.height) ASC",
        "landscape": "(1.0 * i.width / CASE WHEN i.height=0 THEN 1 ELSE i.height END) DESC",
        "portrait": "(1.0 * i.width / CASE WHEN i.height=0 THEN 1 ELSE i.height END) ASC",
        "filesize": "i.filesize DESC",
        "filesize_asc": "i.filesize ASC",
        "width": "i.width DESC",
        "height": "i.height DESC",
    }
    return mapping.get(key)


def parse_search_query(bottle: Bottle, query: str) -> _ParsedQuery:
    parsed = _ParsedQuery()
    tokens = query.replace(",", " ").split()
    if not tokens:
        return parsed
    parsed.empty = False
    for raw in tokens:
        token = raw.strip()
        if not token:
            continue
        lower = token.lower()

        if lower.startswith("order:"):
            order = _order_sql(lower.split(":", 1)[1])
            if order:
                parsed.order_sql = order
            continue

        negated = False
        body = token
        if body.startswith("-") and len(body) > 1:
            negated = True
            body = body[1:]
            lower = body.lower()

        if ":" in body:
            key, value = body.split(":", 1)
            key = key.lower()
            value = value.strip()
            if not value:
                continue
            if key == "user":
                sql = (
                    "i.user_id IN (SELECT user_id FROM users "
                    "WHERE lower(user_name)=?)"
                )
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.append(value.lower())
                continue
            if key in ("md5", "hash"):
                sql = "lower(i.hash) LIKE ?"
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.append(value.lower() + "%")
                continue
            if key == "rating":
                ids = _rating_ids_matching(bottle, value)
                if not ids:
                    # Impossible match / exclude-nothing
                    if negated:
                        continue
                    parsed.clauses.append("0")
                    continue
                marks = ",".join("?" * len(ids))
                expr = (
                    "CASE WHEN i.rating_id IS NULL OR i.rating_id = 0 "
                    "THEN 1 ELSE i.rating_id END"
                )
                sql = f"{expr} IN ({marks})"
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.extend(ids)
                continue
            if key in ("id", "width", "height", "filesize"):
                col = {
                    "id": "i.image_id",
                    "width": "i.width",
                    "height": "i.height",
                    "filesize": "i.filesize",
                }[key]
                rng = parse_range_sql(col, value)
                if rng is None:
                    continue
                sql, params = rng
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.extend(params)
                continue
            if key == "mpixels":
                rng = parse_range_sql(
                    "(1.0 * i.width * i.height / 1000000.0)", value
                )
                if rng is None:
                    continue
                sql, params = rng
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.extend(params)
                continue
            if key == "ratio":
                # 16:9 or 1.777
                if ":" in value:
                    a_s, b_s = value.split(":", 1)
                    try:
                        target = float(a_s) / float(b_s)
                    except ValueError:
                        continue
                else:
                    try:
                        target = float(value)
                    except ValueError:
                        continue
                lo, hi = target * 0.95, target * 1.05
                sql = (
                    "(1.0 * i.width / CASE WHEN i.height=0 THEN 1 ELSE i.height END)"
                    " BETWEEN ? AND ?"
                )
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.extend([lo, hi])
                continue
            if key == "ext":
                sql = "lower(i.ext) = ?"
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.append(value.lower().lstrip("."))
                continue
            if key == "source":
                sql = "lower(COALESCE(i.source,'')) LIKE ?"
                if negated:
                    sql = f"NOT ({sql})"
                parsed.clauses.append(sql)
                parsed.params.append(value.lower() + "%")
                continue
            if key == "parent":
                if value.lower() == "none":
                    sql = "(i.parent_id IS NULL OR i.parent_id = 0)"
                    if negated:
                        sql = f"NOT ({sql})"
                    parsed.clauses.append(sql)
                else:
                    try:
                        pid = int(value)
                    except ValueError:
                        continue
                    sql = "(i.parent_id = ? OR i.image_id = ?)"
                    if negated:
                        sql = f"NOT ({sql})"
                    parsed.clauses.append(sql)
                    parsed.params.extend([pid, pid])
                continue
            # Unknown meta: treat as a literal tag including the colon.
            body = token.lstrip("-")
            lower = body.lower()

        if "*" in lower:
            if negated:
                parsed.wild_exclude.append(lower)
            else:
                parsed.wild_include.append(lower)
            continue
        if lower.startswith("~") and len(lower) > 1:
            parsed.or_tags.append(lower[1:])
            continue
        if negated:
            parsed.exclude.append(lower)
        else:
            parsed.include.append(lower)
    return parsed


def search_images(
    bottle: Bottle,
    query: str,
    limit: int | None = None,
    show_ratings: str | None = None,
) -> list[dict]:
    parsed = parse_search_query(bottle, query)
    rating_clause, rating_params = rating_sql(show_ratings)

    include_ids = resolve_tag_ids(bottle, parsed.include)
    if any(t and not resolve_tag_ids(bottle, [t]) for t in parsed.include):
        return []

    wild_groups: list[list[int]] = []
    for pattern in parsed.wild_include:
        ids = _resolve_tag_ids_like(bottle, pattern)
        if not ids:
            return []
        wild_groups.append(ids)

    exclude_ids = list(
        dict.fromkeys(
            [
                *resolve_tag_ids(bottle, parsed.exclude),
                *[
                    tid
                    for pattern in parsed.wild_exclude
                    for tid in _resolve_tag_ids_like(bottle, pattern)
                ],
            ]
        )
    )

    or_ids = resolve_tag_ids(bottle, parsed.or_tags)
    if parsed.or_tags and not or_ids:
        return []

    tag_filters: list[str] = []
    tag_params: list = []

    if include_ids:
        placeholders = ",".join("?" * len(include_ids))
        tag_filters.append(
            f"""i.image_id IN (
                SELECT it.image_id FROM image_tags it
                WHERE it.tag_id IN ({placeholders})
                GROUP BY it.image_id
                HAVING COUNT(DISTINCT it.tag_id) = ?
            )"""
        )
        tag_params.extend([*include_ids, len(include_ids)])

    for group in wild_groups:
        placeholders = ",".join("?" * len(group))
        tag_filters.append(
            f"""i.image_id IN (
                SELECT it.image_id FROM image_tags it
                WHERE it.tag_id IN ({placeholders})
            )"""
        )
        tag_params.extend(group)

    if or_ids:
        placeholders = ",".join("?" * len(or_ids))
        tag_filters.append(
            f"""i.image_id IN (
                SELECT it.image_id FROM image_tags it
                WHERE it.tag_id IN ({placeholders})
            )"""
        )
        tag_params.extend(or_ids)

    if exclude_ids:
        placeholders = ",".join("?" * len(exclude_ids))
        tag_filters.append(
            f"""i.image_id NOT IN (
                SELECT it.image_id FROM image_tags it
                WHERE it.tag_id IN ({placeholders})
            )"""
        )
        tag_params.extend(exclude_ids)

    where_parts = ["1=1", *parsed.clauses, *tag_filters]
    where_sql = " AND ".join(where_parts)
    sql = f"""
        SELECT i.image_id, i.hash, i.ext, i.filename, i.width, i.height,
               i.filesize, i.rating_id
        FROM images i
        WHERE {where_sql}
        {rating_clause}
        ORDER BY {parsed.order_sql}
    """
    params: list = [*parsed.params, *tag_params, *rating_params]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    rows = bottle.conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def tags_for_image(
    bottle: Bottle, image_id: int
) -> list[tuple[int, str, str, str, str]]:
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


# Same fallback as the image tag tree when a tag has no category color.
_EXISTING_TAG_FALLBACK = "#888888"


def existing_tag_colors(bottle: Bottle) -> dict[str, str]:
    """Lowercased tag and alias names mapped to a display color.

    Category color when the tag has one, otherwise ``#888888``. Aliases
    use the target tag's color. A real tag name wins over an alias that
    spells the same word. Names that are not tags are absent.
    """
    out: dict[str, str] = {}

    def _put(raw_name, raw_color) -> None:
        key = str(raw_name or "").strip().lower()
        if not key or key in out:
            return
        text = str(raw_color or "").strip()
        out[key] = text or _EXISTING_TAG_FALLBACK

    rows = bottle.conn.execute(
        """
        SELECT t.tag_name AS name, c.color AS color
        FROM tags t
        LEFT JOIN tag_categories c ON c.category_id = t.category_id
        """
    ).fetchall()
    for row in rows:
        _put(row["name"], row["color"])
    aliases = bottle.conn.execute(
        """
        SELECT a.alias AS name, c.color AS color
        FROM tag_aliases a
        JOIN tags t ON t.tag_id = a.tag_id
        LEFT JOIN tag_categories c ON c.category_id = t.category_id
        """
    ).fetchall()
    for row in aliases:
        _put(row["name"], row["color"])
    return out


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
