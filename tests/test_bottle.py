from imgdb_app.bottle import discover_bottles, library_root


def test_library_root_is_parent_of_source():
    root = library_root()
    assert (root / "source" / "imgdb_app").is_dir()
    assert (root / "source" / "imgdb.sh").is_file()


def test_discover_scans_parent_of_repo():
    names = {p.name for p in discover_bottles()}
    # Live layout: bottles sit next to source/ (.. from the git tree).
    assert names >= {"2d", "3d"}
