from pathlib import Path

from imgdb_app.bottle import (
    DEFAULT_KNOWN_BOTTLES,
    discover_bottles,
    load_local_settings,
)


def test_missing_local_config_uses_defaults(tmp_path: Path):
    missing = tmp_path / "imgdb.local.ini"
    root, known = load_local_settings(missing)
    assert known == DEFAULT_KNOWN_BOTTLES
    # Path is still resolved; exact root comes from repo layout when path missing.
    assert root.is_absolute()


def test_local_config_known_and_root(tmp_path: Path):
    lib = tmp_path / "lib"
    lib.mkdir()
    cfg = tmp_path / "imgdb.local.ini"
    cfg.write_text(
        "[library]\n"
        f"root = {lib}\n"
        "[bottles]\n"
        "known = alpha, beta\n",
        encoding="utf-8",
    )
    root, known = load_local_settings(cfg)
    assert root == lib.resolve()
    assert known == ("alpha", "beta")


def test_empty_known_means_no_prefer_list(tmp_path: Path):
    cfg = tmp_path / "imgdb.local.ini"
    cfg.write_text("[bottles]\nknown =\n", encoding="utf-8")
    _root, known = load_local_settings(cfg)
    assert known == ()


def test_discover_scans_siblings_under_root(tmp_path: Path):
    lib = tmp_path / "lib"
    bottle = lib / "extra"
    data = bottle / "data"
    data.mkdir(parents=True)
    (bottle / "images").mkdir()
    (bottle / "imgdb.ini").write_text(
        f"data={data}\nimages={bottle / 'images'}\n", encoding="utf-8"
    )
    (data / "imgdb.sqlite").write_bytes(b"")
    names = {p.name for p in discover_bottles(root=lib)}
    assert "extra" in names
