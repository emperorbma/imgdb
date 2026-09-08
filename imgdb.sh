#!/bin/sh
# Repo launcher. Bottles are siblings of this tree (../2d, ../3d, …).
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$HERE/imgdb" "$@"
