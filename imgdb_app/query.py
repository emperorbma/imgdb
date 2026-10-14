"""Admin SQL grid. One statement. A result set is shown; other statements commit."""

from __future__ import annotations

from dataclasses import dataclass

from .bottle import Bottle

DISPLAY_LIMIT = 500


@dataclass
class SqlResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool
    rowcount: int
    changed: bool


def list_tables(bottle: Bottle) -> list[str]:
    rows = bottle.conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()
    return [str(row[0]) for row in rows]


def run_sql(bottle: Bottle, sql: str, limit: int = DISPLAY_LIMIT) -> SqlResult:
    text = sql.strip().rstrip(";").strip()
    if not text:
        raise ValueError("empty SQL")
    if ";" in text:
        raise ValueError("one statement at a time")
    cur = bottle.conn.execute(text)
    if cur.description:
        columns = [str(col[0]) for col in cur.description]
        fetched = cur.fetchmany(limit + 1)
        truncated = len(fetched) > limit
        return SqlResult(columns, fetched[:limit], truncated, len(fetched[:limit]), False)
    bottle.conn.commit()
    return SqlResult([], [], False, int(cur.rowcount), True)
