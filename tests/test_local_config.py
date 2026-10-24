from pathlib import Path

import pytest

from imgdb_app import bottle as bottle_mod
from imgdb_app.bottle import (
    DEFAULT_KNOWN_BOTTLES,
    add_bottle_from_path,
    create_bottle,
    discover_bottles,
    known_entry_for,
    load_local_settings,
    local_config_path,
    resolve_known_entry,
    set_library_root,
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


def test_add_bottle_from_path_registers_relative_name(tmp_path: Path):
    lib = tmp_path / "lib"
    cfg = tmp_path / "imgdb.local.ini"
    cfg.write_text(
        f"[library]\nroot = {lib}\n[bottles]\nknown =\n", encoding="utf-8"
    )
    bottle = create_bottle("archive", root=lib)
    bottle.close()
    added = add_bottle_from_path(lib / "archive", config_path=cfg)
    assert added == (lib / "archive").resolve()
    root, known = load_local_settings(cfg)
    assert root == lib.resolve()
    assert known == ("archive",)
    assert known_entry_for(added, root) == "archive"


def test_add_bottle_from_path_registers_absolute_outside_root(tmp_path: Path):
    lib = tmp_path / "lib"
    other = tmp_path / "elsewhere"
    cfg = tmp_path / "imgdb.local.ini"
    cfg.write_text(
        f"[library]\nroot = {lib}\n[bottles]\nknown =\n", encoding="utf-8"
    )
    lib.mkdir()
    bottle = create_bottle("ext", root=other)
    bottle.close()
    added = add_bottle_from_path(other / "ext", config_path=cfg)
    _root, known = load_local_settings(cfg)
    assert known == (str(added),)
    assert resolve_known_entry(known[0], lib) == added


def test_add_bottle_from_path_idempotent(tmp_path: Path):
    lib = tmp_path / "lib"
    cfg = tmp_path / "imgdb.local.ini"
    cfg.write_text(
        f"[library]\nroot = {lib}\n[bottles]\nknown =\n", encoding="utf-8"
    )
    create_bottle("once", root=lib).close()
    add_bottle_from_path(lib / "once", config_path=cfg)
    add_bottle_from_path(lib / "once", config_path=cfg)
    _root, known = load_local_settings(cfg)
    assert known == ("once",)


def test_add_bottle_from_path_rejects_non_bottle(tmp_path: Path):
    cfg = tmp_path / "imgdb.local.ini"
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        add_bottle_from_path(empty, config_path=cfg)


def test_set_library_root_writes_config_and_preserves_known(tmp_path: Path):
    cfg = tmp_path / "imgdb.local.ini"
    old_lib = tmp_path / "old"
    new_lib = tmp_path / "new"
    old_lib.mkdir()
    new_lib.mkdir()
    cfg.write_text(
        f"[library]\nroot = {old_lib}\n[bottles]\nknown = 2d, 3d\n",
        encoding="utf-8",
    )
    got = set_library_root(new_lib, config_path=cfg)
    assert got == new_lib.resolve()
    root, known = load_local_settings(cfg)
    assert root == new_lib.resolve()
    assert known == ("2d", "3d")


def test_set_library_root_rejects_missing_dir(tmp_path: Path):
    cfg = tmp_path / "imgdb.local.ini"
    with pytest.raises(NotADirectoryError):
        set_library_root(tmp_path / "nope", config_path=cfg)


def test_library_root_env_overrides_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg = tmp_path / "imgdb.local.ini"
    coded = tmp_path / "imgdb-data"
    coded.mkdir()
    other = tmp_path / "wrong"
    other.mkdir()
    cfg.write_text(
        f"[library]\nroot = {other}\n[bottles]\nknown =\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("IMGDB_LIBRARY_ROOT", str(coded))
    root, known = load_local_settings(cfg)
    assert root == coded.resolve()
    assert known == ()


def test_local_config_path_prefers_parent_over_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo = tmp_path / "source"
    parent = tmp_path
    repo.mkdir()
    parent_cfg = parent / "imgdb.local.ini"
    repo_cfg = repo / "imgdb.local.ini"
    data_root = tmp_path / "imgdb-data"
    data_root.mkdir()
    parent_cfg.write_text(
        f"[library]\nroot = {data_root}\n[bottles]\nknown = 2d, 3d\n",
        encoding="utf-8",
    )
    # Accidental/empty repo copy must not win.
    repo_cfg.write_text(
        f"[library]\nroot = {parent}\n[bottles]\nknown =\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(bottle_mod, "repo_root", lambda: repo)
    monkeypatch.delenv("IMGDB_LOCAL_CONFIG", raising=False)
    monkeypatch.delenv("IMGDB_LIBRARY_ROOT", raising=False)
    assert local_config_path() == parent_cfg.resolve()
    root, known = load_local_settings()
    assert root == data_root.resolve()
    assert known == ("2d", "3d")


def test_discover_skips_ini_without_sqlite(tmp_path: Path):
    lib = tmp_path / "lib"
    stale = lib / "2d"
    stale.mkdir(parents=True)
    (stale / "imgdb.ini").write_text("data=data\nimages=images\n", encoding="utf-8")
    # No sqlite — must not appear as a bottle.
    assert discover_bottles(root=lib) == []


def test_discover_known_remaps_stale_absolute_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo = tmp_path / "source"
    repo.mkdir()
    old_root = tmp_path / "imgdb"
    new_root = tmp_path / "imgdb-data"
    old_root.mkdir()
    cfg = tmp_path / "imgdb.local.ini"
    # Prefer-list still points at the old absolute location.
    cfg.write_text(
        f"[library]\nroot = {new_root}\n"
        f"[bottles]\nknown = {old_root / '2d'}\n",
        encoding="utf-8",
    )
    bottle = create_bottle("2d", root=new_root)
    bottle.close()
    monkeypatch.setattr(bottle_mod, "repo_root", lambda: repo)
    monkeypatch.delenv("IMGDB_LOCAL_CONFIG", raising=False)
    monkeypatch.delenv("IMGDB_LIBRARY_ROOT", raising=False)
    found = discover_bottles()
    assert [p.resolve() for p in found] == [(new_root / "2d").resolve()]
