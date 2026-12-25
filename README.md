# imgdb (Python)

Local tagged-image bottles. Sign on, pick a library, search/view.

This project is MIT licensed.

Git:

- working tree: `~/imgdb/source` (`master`)
- origin: `https://github.com/emperorbma/imgdb.git` (private)

This directory is a **uv** project (`pyproject.toml` + `uv.lock`). On another
machine:

```
# once: https://docs.astral.sh/uv/getting-started/installation/
cd ~/imgdb/source   # or a clone of this tree
uv sync --group dev
uv run pytest -q
uv run imgdb --base=/path/to/bottle
```

`./imgdb` calls `uv run` when `uv` is on `PATH` (this box: `~/.local/bin/uv`).
If uv is missing it uses `.venv/bin/python` or system `python3`.

FFmpeg (video posters) and ImageMagick (`magick`, GIF thumbs fallback) stay
**system** packages; they are not in the lockfile.

A bottle is a directory with `imgdb.ini`, a sqlite catalog, and an images folder. Relative bottle names resolve against a **library root** (default: parent of this git tree). The picker lists bottles there. `--base` opens one without the picker.

Library master config: prefer `imgdb.master.ini` **beside** this repo (`../imgdb.master.ini`), or in the repo; legacy `imgdb.local.ini` is still read if no master file exists. Or use **File → Bottles → Library Root…** / **Add Bottle from Path…**. Set `[library] root=` to the directory that contains bottle folders (for example `/home/you/imgdb-data`). `bottles.known` may list names under that root and/or absolute paths (stale absolute paths are remapped by basename under the current root). Optional env overrides: `IMGDB_LIBRARY_ROOT`, `IMGDB_MASTER_CONFIG` (legacy: `IMGDB_LOCAL_CONFIG`).

```
~/imgdb/imgdb.sh
~/imgdb/imgdb.sh --base=/path/to/bottle
~/imgdb/imgdb.sh --base=/path/to/bottle --search='tag1 tag2' --limit=20
```

`~/imgdb/imgdb.sh` execs `source/imgdb.sh`.

Search is one SQL AND of tags (aliases resolved). Grid thumbs go in `{base}/thumbs/`. GIF uses QMovie; mp4/webm use Qt Multimedia; jpeg/png/webp use QPixmap.

Add / Replace / Save File use the same MD5 as the old app (`MD5Print(MD5File)` = Python `hashlib.md5` hex). Duplicate add offers the existing image id.

Tests (`pytest` in this directory) build a **dummy bottle** under a temp dir (`tests/schema.sql` + two tiny PNGs). One test also checks file hashes against a live catalog when that catalog is on this machine.
