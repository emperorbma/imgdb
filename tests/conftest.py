from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from PIL import Image

from imgdb_app.bottle import Bottle
from imgdb_app.files import add_image, file_md5

ROOT = Path(__file__).resolve().parent
SCHEMA = (ROOT / "schema.sql").read_text(encoding="utf-8")
LIVE_2D = Path("/home/emperorbma/imgdb/2d")


@pytest.fixture
def dummy_bottle(tmp_path: Path) -> Bottle:
    """Empty bottle with the Lazarus schema, then two tiny PNGs ingested."""
    base = tmp_path / "dummy"
    data = base / "data"
    images = base / "images"
    data.mkdir(parents=True)
    images.mkdir()
    (base / "imgdb.ini").write_text(f"data={data}\nimages={images}\n")
    conn = sqlite3.connect(str(data / "imgdb.sqlite"))
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    bottle = Bottle(base)
    red = tmp_path / "red.png"
    blue = tmp_path / "blue.png"
    _solid_png(red, (255, 0, 0))
    _solid_png(blue, (0, 0, 255))
    add_image(bottle, red)
    add_image(bottle, blue)
    return bottle


def _solid_png(path: Path, color: tuple[int, int, int], size: int = 8) -> None:
    Image.new("RGB", (size, size), color).save(path)


@pytest.fixture
def live_2d() -> Path:
    if not (LIVE_2D / "data" / "imgdb.sqlite").is_file():
        pytest.skip("live 2d bottle not present")
    return LIVE_2D
