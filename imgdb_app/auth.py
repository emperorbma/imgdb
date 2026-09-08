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
