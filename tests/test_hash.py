"""New hashes must match Lazarus MD5Print(MD5File) / existing sqlite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from imgdb_app.files import file_md5


def test_md5_is_lowercase_32_hex(tmp_path: Path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"imgdb")
    h = file_md5(p)
    assert len(h) == 32
    assert h == h.lower()
    assert int(h, 16) >= 0


def test_md5_matches_live_2d_rows(live_2d: Path):
    db = live_2d / "data" / "imgdb.sqlite"
    images = live_2d / "images"
    con = sqlite3.connect(str(db))
    rows = con.execute("SELECT hash FROM images LIMIT 25").fetchall()
    con.close()
    checked = 0
    for (stored,) in rows:
        f = images / stored[:2] / stored
        if not f.is_file():
            continue
        assert file_md5(f) == stored.lower(), stored
        checked += 1
    assert checked >= 5


def test_dummy_bottle_hashes_match_files(dummy_bottle):
    rows = dummy_bottle.conn.execute("SELECT hash FROM images").fetchall()
    assert len(rows) == 2
    for (stored,) in rows:
        f = dummy_bottle.file_for(stored)
        assert f.is_file()
        assert file_md5(f) == stored
