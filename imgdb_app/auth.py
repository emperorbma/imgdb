"""User login. Admin menu is only for is_admin='Y', same as Lazarus."""

from __future__ import annotations

from dataclasses import dataclass

from .bottle import Bottle


@dataclass
class User:
    user_id: int
    name: str
    is_admin: bool
    show_ratings: str


def login(bottle: Bottle, username: str, password: str) -> User | None:
    name = username.strip()
    if not name:
        return None
    row = bottle.conn.execute(
        """
        SELECT u.user_id, u.user_name, u.password, u.show_ratings,
               c.is_admin
        FROM users u
        LEFT JOIN user_classes c ON c.user_class_id = u.user_class_id
        WHERE u.user_name = ?
        """,
        (name,),
    ).fetchone()
    if row is None:
        return None
    stored = row["password"] or ""
    given = password or ""
    if stored.casefold() != given.casefold():
        return None
    return User(
        user_id=int(row["user_id"]),
        name=row["user_name"],
        is_admin=(row["is_admin"] or "N").upper() == "Y",
        show_ratings=row["show_ratings"] or "",
    )


def parse_show_ratings(show_ratings: str | None) -> set[int] | None:
    """Rating ids this user may see.

    None means unrestricted. A blank value is unrestricted, which is how an
    unset account is stored. Any other text is an explicit list. ``-`` or
    other text with no ids means the user sees no rated images.
    """
    if show_ratings is None:
        return None
    raw = show_ratings.strip()
    if not raw:
        return None
    ids: set[int] = set()
    for part in raw.replace(",", ";").split(";"):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


def effective_rating_id(rating_id: int | None) -> int:
    """Old inserts stored unrated as 0. The ratings row for unrated is 1."""
    rid = int(rating_id or 0)
    return 1 if rid == 0 else rid


def rating_allowed(show_ratings: str | None, rating_id: int | None) -> bool:
    allowed = parse_show_ratings(show_ratings)
    if allowed is None:
        return True
    return effective_rating_id(rating_id) in allowed


def format_show_ratings(
    rating_ids: list[int],
    *,
    all_ids: set[int] | None = None,
) -> str:
    """Serialize a visibility list for ``users.show_ratings``.

    Empty selection → ``-`` (see nothing). Selecting every known rating id
    → blank string (unrestricted, same as Admin's seeded default).
    """
    ids = sorted({int(i) for i in rating_ids})
    if not ids:
        return "-"
    if all_ids is not None and set(ids) == {int(i) for i in all_ids}:
        return ""
    return ";".join(str(i) for i in ids)


def list_ratings(bottle: Bottle) -> list[tuple[int, str]]:
    rows = bottle.conn.execute(
        """
        SELECT rating_id, description, orig_code
        FROM ratings
        ORDER BY rating_id
        """
    ).fetchall()
    out: list[tuple[int, str]] = []
    for row in rows:
        label = row["description"] or row["orig_code"] or str(row["rating_id"])
        out.append((int(row["rating_id"]), str(label)))
    return out


def save_show_ratings(bottle: Bottle, user_id: int, rating_ids: list[int]) -> str:
    all_ids = {rid for rid, _label in list_ratings(bottle)}
    text = format_show_ratings(rating_ids, all_ids=all_ids or None)
    bottle.conn.execute(
        "UPDATE users SET show_ratings=? WHERE user_id=?",
        (text, user_id),
    )
    bottle.conn.commit()
    return text


def rating_sql(show_ratings: str | None, alias: str = "i") -> tuple[str, list[int]]:
    """Extra AND clause for image queries. Empty SQL means no restriction."""
    allowed = parse_show_ratings(show_ratings)
    if allowed is None:
        return "", []
    if not allowed:
        return " AND 0", []
    marks = ",".join("?" * len(allowed))
    expr = (
        f"CASE WHEN {alias}.rating_id IS NULL OR {alias}.rating_id = 0 "
        f"THEN 1 ELSE {alias}.rating_id END"
    )
    return f" AND {expr} IN ({marks})", sorted(allowed)
