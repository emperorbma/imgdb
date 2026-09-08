from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .bottle import Bottle
from .search import search_images, tags_for_image


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imgdb")
    p.add_argument(
        "--base",
        default=None,
        help="bottle directory (imgdb.ini). Default: GUI picker.",
    )
    p.add_argument("--search", metavar="TAGS", help="CLI tag search (AND); no GUI")
    p.add_argument("--limit", type=int, default=50)
    args = p.parse_args(argv)

    if args.search is not None:
        base = Path(args.base) if args.base else Path.cwd()
        bottle = Bottle(base)
        rows = search_images(bottle, args.search, limit=args.limit)
        for rec in rows:
            path = bottle.file_for(rec["hash"])
            print(f"{rec['image_id']}\t{rec['ext']}\t{path}\t{rec['filename']}")
        bottle.close()
        return 0

    from .gui import run_gui

    base = Path(args.base) if args.base else None
    return run_gui(base)


if __name__ == "__main__":
    sys.exit(main())
