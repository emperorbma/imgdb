# imgdb (Python)

Local tagged-image bottles. Sign on, pick a library, search/view.

Git (same local-bare pattern as the Lazarus app):

- working tree: `~/imgdb/source` (`master`)
- origin: `file:///home/emperorbma/Projects/imgdb.git/`
- old Lazarus: `~/imgdb/source.old` → `file:///home/emperorbma/Projects/imgdb-old.git/`

This directory is a **uv** project (`pyproject.toml` + `uv.lock`). On another
machine:

```
# once: https://docs.astral.sh/uv/getting-started/installation/
cd ~/imgdb/source   # or a clone of this tree
uv sync --group dev
uv run pytest -q
uv run imgdb --base=/path/to/2d
```

`./imgdb` calls `uv run` when `uv` is on `PATH` (this box: `~/.local/bin/uv`).
If uv is missing it uses `.venv/bin/python` or system `python3`.

FFmpeg (video posters) and ImageMagick (`magick`, GIF thumbs fallback) stay
**system** packages; they are not in the lockfile.

Lazarus original: `~/imgdb/source.old`  
Bottles (data): `~/imgdb/2d`, `3d`, `.zx2`, `.zx3`

```
./imgdb.sh             # repo launcher (picker scans .. for bottles)
./imgdb.sh --base=/home/emperorbma/imgdb/2d
./imgdb.sh --base=. --search='tag1 tag2' --limit=20
```

Bottle dirs (`2d/imgdb.sh` etc.) exec `../source/imgdb.sh --base=$DIR`.
`~/imgdb/imgdb.sh` execs `source/imgdb.sh` with no base (picker).

From a bottle dir (`2d`, `3d`, …), `./imgdb.sh` is `--base=.`.
From `~/imgdb/imgdb.sh` (the library root, not a bottle) the GUI picker opens.

Search is one SQL AND of tags (aliases resolved). Grid thumbs go in `{base}/thumbs/`. GIF uses QMovie; mp4/webm use Qt Multimedia; jpeg/png/webp use QPixmap.

Add / Replace / Save File use the same MD5 as Lazarus (`MD5Print(MD5File)` = Python `hashlib.md5` hex). Duplicate add offers the existing image id.

Tests (`pytest` in this directory) build a **dummy bottle** under a temp dir (`tests/schema.sql` + two tiny PNGs). `test_md5_matches_live_2d_rows` also checks hashes against the real 2d catalog.

Old FPC binary: `~/imgdb/source.old/imgdb --base=…`.
