Python `imgdb` lives here. Design write-up for the old app: `~/imgdb/source.old/NOTES.md`.

- Bottles unchanged: `2d`, `3d`, `.zx2`, `.zx3`
- Launch: `imgdb` or `~/imgdb/2d/imgdb.sh` (wrapper uses **uv** when present)
- Env: `uv.lock` + `.python-version`; other machine: `uv sync --group dev`
- Lazarus fallback: `~/imgdb/source.old/imgdb --base=/home/emperorbma/imgdb/2d`

## Original vs Python (feature gap)

| Original | Python now |
| --- | --- |
| `--base` / bottle | Yes (picker + `--base`) |
| Tag search (AND, aliases) | Yes, one SQL query |
| Search grid | Yes, thumbs (80 of hits), not 10 full originals |
| Tag tree by category color; memo edit; Save; click tag → search | Yes |
| Left/right page search; First/Last/Goto page | Yes (10/page) |
| Image First/Last/Next/Prior, Go to ID, Fit screen | Yes |
| Open File (external viewer) | Yes (xdg-open / QDesktopServices) |
| Add File (MD5, copy into `XX/<md5>`, dedup) | Yes (viewer + main; tests) |
| Replace File | Yes (viewer; tests) |
| Save File (export copy out) | Yes (viewer; tests) |
| User login / Change User / Admin only if `is_admin='Y'` | Yes (plaintext password, same as Lazarus; 2d Admin password is empty) |
| User Settings / ratings visibility filter | **No** |
| Admin: Backup sqlite | Yes (`{base}/backup/imgdb.sqlite`) |
| Admin: Edit Aliases | Yes |
| Admin: Recount Tags | Yes (one SQL UPDATE) |
| Admin: Query Util (raw SQL grid) | **No** |
| Scan `images/` for files not in sqlite (`AddMissingFilesFromDBDirs`) | **Commented out in Pascal too** |
| Pools / `tag_implications` | Schema only, never a UI |

Daily path that still matters: **add/replace/export**, **next/prev in search and by id**, **aliases editor**, **backup**. Login is weaker on a private single-seat box. Query util is nice-to-have.
