Python `imgdb` lives here.

- Bottles stay separate directories beside this tree. The picker finds them. They are not in git.
- Library master config / prefer-list / root: `imgdb.master.ini` in the repo or beside it (`../imgdb.master.ini`; legacy `imgdb.local.ini` still read), or File → Bottles → Library Root…. Env: `IMGDB_LIBRARY_ROOT`, `IMGDB_MASTER_CONFIG` (legacy `IMGDB_LOCAL_CONFIG`).
- Launch: `~/imgdb/imgdb.sh` (picker; wrapper uses **uv** when present). `--base` opens one bottle.
- Env: `uv.lock` + `.python-version`; other machine: `uv sync --group dev`

## Original vs Python (feature gap)

| Original | Python now |
| --- | --- |
| `--base` / bottle | Yes (picker + `--base`) |
| Tag search (AND / OR `~` / NOT `-` / wildcards `*`; aliases) | Yes (yande.re-style subset) |
| Meta search (`user:` `md5:` `rating:` `id:` `width:` `height:` `mpixels:` `ratio:` `ext:` `source:` `parent:` `order:`) | Yes (Search screen ? button; User Settings still filter ratings) |
| Search screen hashes a chosen file into `md5:` (no import) | Yes (tests) |
| Search grid | Yes, thumbs (paged; per-page size), not 10 full originals |
| Tag tree by category color; memo edit; Save; click tag → search | Yes (always on Image View; new tags category none/0) |
| Image-id nav (Go to / First–Last) | Optional panel (Window → ID Navigation; on by default for Admin) |
| Search as default front-end for non-admin | Yes (Admin still opens on Image View) |
| EXIF metadata view | Yes (Image View EXIF… when present; Pillow) |
| Image View info (original filename, size, hash, stored path) | Yes (matches Search label name; blob path secondary) |
| Left/right page search; First/Last/Goto page; per-page size | Yes (←/→; 10/20/50/100) |
| Tag tree context menu (search/copy/remove; admin rename/category) | Yes (viewer; tests) |
| Import forced extra tags for whole batch | Yes (every Add File mode; tests) |
| Import duplicate hash can still apply tags | Yes (every Add File mode; tests) |
| Image First/Last/Next/Prior, Go to ID; pane scales to fit; Actual size is 1:1 | Yes |
| Image View keyboard (←/→, Home/End, Ctrl+G go-to, Ctrl+F search) | Yes (viewer shortcuts; tests) |
| Image View zoom in/out/fit (Ctrl++/−/0, Ctrl+wheel); scrollbars when oversized | Yes (viewer; tests) |
| Video overlay (pause, seek, volume; starts paused; Space toggles) | Yes (viewer; tests) |
| Import (single file default; folder; filename tags) | Yes (Add File opens the dialog; last mode and shared options stay for the session; tests) |
| Import folder (chosen folder stays the root; directory tokens, then subdirectory names; existing tags colored; preview) | Yes (Folder mode on the Add File dialog; tests) |
| Import tags from a board filename (toggle suggestions; redo parse; Uncheck all) | Yes (filename-tag mode on the Add File dialog; tests) |
| Import preview can leave individual files out | Yes (Import Folder; tests) |
| Import delete input files after success (confirm; default off; No cancels the import, including subdirectory tags) | Yes (every Add File mode; tests) |
| Session last browse dir (import/save/add/replace/find-by-file; starts at `$HOME`) | Yes (tests) |
| Session last import mode and shared duplicate/delete checkboxes | Yes (tests) |
| Open File (external viewer) | Yes (xdg-open / QDesktopServices) |
| Add File (MD5, copy into `XX/<md5>`, dedup) | Yes (viewer + main open the import dialog; tests) |
| Replace File | Yes (viewer; tests) |
| Save File (export copy out) | Yes (viewer; session dir or `$HOME` + stem.ext; tests) |
| Transfer to another bottle (copy/move; tag check; optional create tags) | Yes (viewer; create also matches/creates categories; session last dest + checkboxes; tests) |
| Delete current image (file, image row, image_tags links; tags and ID gaps stay) | Yes (Image View Delete; confirm Yes/No, default No; tests) |
| New bottle (empty catalog under library root; optional copy categories) | Yes (picker / File / transfer; tests) |
| Rename bottle (folder + bottles.known; mid-dots OK, no leading dot) | Yes (File → Bottles → Rename Bottle…; tests) |
| Add bottle from path (register in gitignored imgdb.master.ini) | Yes (picker / File / transfer; tests) |
| Library root config (base path for relative bottle names) | Yes (`[library] root=` / File → Bottles → Library Root…; tests) |
| Stale imgdb.ini data=/images= after moving bottles | Falls back to `{base}/data`; rewrites on open / add-from-path / File → Bottles → Repair Bottle Paths… |
| User login / Change User / Admin only if `is_admin='Y'` | Yes (plaintext password, same as Lazarus) |
| User Settings / ratings visibility filter | Yes (File → User Settings… edit window; blank means all; Admin seeded blank) |
| Menus: File (+ Bottles), Window, Admin Editors/Tools | Yes |
| Admin: Backup sqlite | Yes (Admin → Tools → Backup Database; `{base}/backup/imgdb.sqlite`) |
| Admin: Edit Aliases | Yes (Admin → Editors → Aliases…) |
| Admin: Edit Tags (name, category, aliases; rename/merge; delete) | Yes (Admin → Editors → Tags…; confirm drops tag row, aliases, image links; category (none)=0; tests) |
| Tag filter by count (exact, including 0) | Yes (Admin → Editors → Tags…; blank shows every count; unused tags stay; tests) |
| Admin: Edit Categories (singular/plural/color picker; delete clears tags) | Yes (Admin → Editors → Categories…; tests) |
| Admin: Edit Ratings (labels; add/delete with reassign) | Yes (Admin → Editors → Ratings…; tests) |
| Admin: Edit Users (name, password, class, show_ratings) | Yes (Admin → Editors → Users…; tests) |
| Admin: Recount Tags | Yes (Admin → Tools → Recount Tags) |
| Admin: Query Util (raw SQL grid) | Yes (Admin → Tools → Query…; table click → SELECT * LIMIT 100 + run) |
| Scan `images/` for files not in sqlite (`AddMissingFilesFromDBDirs`) | **Commented out in Pascal too** |
| Pools / `tag_implications` | Not in ported schema; never had a UI in Pascal either |

Daily path that still matters: **add/replace/export/transfer**, **next/prev in search and by id**, **aliases editor**, **backup**. Login is weaker on a private single-seat box. Query util is nice-to-have.
