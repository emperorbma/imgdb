from pathlib import Path

from PIL import Image

from imgdb_app.files import add_image, get_image
from imgdb_app.import_folder import (
    ImportResult,
    delete_imported_inputs,
    import_folder,
    path_tags,
    plan_import,
    segment_check_groups,
    successful_input_paths,
    suggest_segment_checks,
    tags_from_checklist,
)
from imgdb_app.search import tags_for_image


def _png(path: Path, color: tuple[int, int, int] = (1, 2, 3)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), color).save(path)


def test_path_tags_masks_above_tag_root(tmp_path: Path):
    root = tmp_path / "In"
    f = root / "artist" / "outdoor" / "a.png"
    _png(f)
    assert path_tags(f, root) == ["artist", "outdoor"]
    assert path_tags(f, root, skip_names=["outdoor"]) == ["artist"]


def test_suggest_segment_checks_defaults(tmp_path: Path):
    source = tmp_path / "drop" / "In"
    f = source / "fox_girl" / "solo" / "x.png"
    _png(f)
    checks = suggest_segment_checks(source)
    names = [n for n, _ in checks]
    assert "fox_girl" in names
    assert "solo" in names
    by_name = {n: c for n, c in checks}
    assert by_name["fox_girl"] is True
    assert by_name["solo"] is True
    # Staging folders at/above source default masked.
    assert by_name.get("In") is False
    assert by_name.get("drop") is False


def test_segment_check_groups_splits_path_from_subdirs(tmp_path: Path):
    source = tmp_path / "drop" / "In"
    _png(source / "fox_girl" / "solo" / "x.png")
    _png(source / "other" / "y.png")
    path_checks, sub_checks = segment_check_groups(source)
    assert path_checks + sub_checks == suggest_segment_checks(source)
    assert path_checks
    assert all(checked is False for _, checked in path_checks)
    assert [name for name, _ in path_checks][-2:] == ["drop", "In"]
    assert sub_checks == [
        ("fox_girl", True),
        ("solo", True),
        ("other", True),
    ]


def test_segment_check_groups_flat_folder_has_no_subdir_names(tmp_path: Path):
    source = tmp_path / "flat"
    _png(source / "a.png")
    path_checks, sub_checks = segment_check_groups(source)
    assert sub_checks == []
    assert path_checks == suggest_segment_checks(source)
    assert all(checked is False for _, checked in path_checks)


def test_segment_check_groups_does_not_repeat_a_path_token(tmp_path: Path):
    source = tmp_path / "solo"
    _png(source / "solo" / "a.png")
    path_checks, sub_checks = segment_check_groups(source)
    assert sub_checks == []
    assert any(name == "solo" and checked is False for name, checked in path_checks)
    assert path_checks + sub_checks == suggest_segment_checks(source)


def test_tags_from_checklist_respects_toggles(tmp_path: Path):
    source = tmp_path / "In"
    f = source / "artist" / "char" / "a.png"
    _png(f)
    checks = [
        ("home", False),
        ("In", False),
        ("artist", True),
        ("char", False),  # mask this subfolder name
    ]
    assert tags_from_checklist(f, source, checks) == ["artist"]
    checks[-1] = ("char", True)
    assert tags_from_checklist(f, source, checks) == ["artist", "char"]


def test_checklist_can_include_source_folder_as_tag(tmp_path: Path):
    source = tmp_path / "In"
    f = source / "solo" / "a.png"
    _png(f)
    checks = [("In", True), ("solo", True)]
    assert tags_from_checklist(f, source, checks) == ["in", "solo"]


def test_plan_import_predicts_files_and_tags(tmp_path: Path):
    source = tmp_path / "In"
    a = source / "alpha" / "1.png"
    b = source / "beta" / "nested" / "2.png"
    _png(a)
    _png(b)
    items = plan_import(source, segment_checks=suggest_segment_checks(source))
    by_rel = {
        str(i.path.relative_to(source)): i.tags for i in items
    }
    assert by_rel["alpha/1.png"] == ["alpha"]
    assert by_rel["beta/nested/2.png"] == ["beta", "nested"]


def test_import_folder_adds_and_tags(dummy_bottle, tmp_path: Path):
    source = tmp_path / "In"
    f = source / "studio" / "a.png"
    _png(f)
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=suggest_segment_checks(source),
        user_id=1,
    )
    assert result.added_count == 1
    _path, iid, tags = result.added[0]
    assert "studio" in tags
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert "studio" in names


def test_import_keeps_full_original_filename(dummy_bottle, tmp_path: Path):
    """Directory path is not stored. The basename is stored unchanged."""
    source = tmp_path / "In"
    name = "夜 の.Shot.final." + ("n" * 70) + ".png"
    assert " " in name
    assert name.count(".") >= 3
    assert len(name) > 64
    path = source / "studio" / name
    _png(path, (12, 34, 56))
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("studio", True)],
        user_id=1,
    )
    assert result.added_count == 1
    iid = result.added[0][1]
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == name
    assert rec["filename"] == path.name


def test_import_forced_extra_tags(dummy_bottle, tmp_path: Path):
    source = tmp_path / "In"
    f = source / "studio" / "a.png"
    _png(f)
    planned = plan_import(
        source,
        segment_checks=[("studio", True)],
        extra_tags="batch_a batch_b",
    )
    assert planned[0].tags[:2] == ["batch_a", "batch_b"]
    assert "studio" in planned[0].tags
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("studio", True)],
        extra_tags=["batch_a", "batch_b"],
        user_id=1,
    )
    names = {t[3] for t in tags_for_image(dummy_bottle, result.added[0][1])}
    assert names >= {"batch_a", "batch_b", "studio"}


def test_import_folder_duplicate_skip_and_tag(dummy_bottle, tmp_path: Path):
    source = tmp_path / "In"
    f = source / "solo" / "a.png"
    _png(f)
    first = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("solo", True)],
        user_id=1,
    )
    assert first.added_count == 1
    again = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("solo", True)],
        on_duplicate="skip",
        user_id=1,
    )
    assert again.added_count == 0
    assert len(again.skipped_dup) == 1
    # Retag path with an extra checked prefix name.
    tagged = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("In", True), ("solo", True)],
        on_duplicate="tag",
        user_id=1,
    )
    assert tagged.tagged_existing_count == 1
    _p, iid, names = tagged.tagged_existing[0]
    assert "in" in names
    assert "solo" in names


def test_parent_directory_stays_root_and_subdirs_are_tokens(tmp_path: Path):
    """A parent folder is the root. Every child folder is a tag token."""
    parent = tmp_path / "incoming"
    first = parent / "first_sub" / "a.png"
    other = parent / "other" / "nested" / "b.png"
    _png(first, (1, 1, 1))
    _png(other, (2, 2, 2))
    checks = suggest_segment_checks(parent)
    names = [n for n, _ in checks]
    by_name = {n: c for n, c in checks}
    assert by_name["incoming"] is False
    assert by_name["first_sub"] is True
    assert by_name["other"] is True
    assert by_name["nested"] is True
    assert names.index("incoming") < names.index("first_sub")
    assert names.index("incoming") < names.index("other")
    items = plan_import(parent, segment_checks=checks)
    by_rel = {str(i.path.relative_to(parent)): i.tags for i in items}
    assert by_rel["first_sub/a.png"] == ["first_sub"]
    assert by_rel["other/nested/b.png"] == ["other", "nested"]
    # Masking a subdir token does not move the root onto that child.
    masked = [(n, c and n != "first_sub") for n, c in checks]
    planned = plan_import(parent, segment_checks=masked)
    by_rel = {str(i.path.relative_to(parent)): i.tags for i in planned}
    assert by_rel["first_sub/a.png"] == []
    assert by_rel["other/nested/b.png"] == ["other", "nested"]
    assert "incoming" not in by_rel["first_sub/a.png"]


def test_files_directly_in_chosen_root_have_no_subdir_tags(tmp_path: Path):
    source = tmp_path / "incoming"
    _png(source / "a.png")
    checks = suggest_segment_checks(source)
    assert checks
    assert all(not checked for _name, checked in checks)
    assert dict(checks)["incoming"] is False
    items = plan_import(source, segment_checks=checks)
    assert items[0].tags == []
    assert items[0].include is True


def test_exclude_paths_leave_files_out(dummy_bottle, tmp_path: Path):
    source = tmp_path / "incoming"
    keep = source / "first_sub" / "keep.png"
    leave = source / "other" / "leave.png"
    _png(keep, (3, 3, 3))
    _png(leave, (4, 4, 4))
    checks = suggest_segment_checks(source)
    planned = plan_import(source, segment_checks=checks, exclude_paths=[leave])
    by_name = {i.path.name: i.include for i in planned}
    assert by_name == {"keep.png": True, "leave.png": False}
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=checks,
        exclude_paths=[leave],
        delete_sources=True,
        user_id=1,
    )
    assert result.added_count == 1
    assert result.added[0][0].name == "keep.png"
    assert not keep.exists()
    assert leave.is_file()
    names = {t[3] for t in tags_for_image(dummy_bottle, result.added[0][1])}
    assert "first_sub" in names
    assert "other" not in names


def test_import_folder_does_not_delete_by_default(dummy_bottle, tmp_path: Path):
    source = tmp_path / "incoming"
    f = source / "solo" / "a.png"
    _png(f, (5, 5, 5))
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=suggest_segment_checks(source),
        user_id=1,
    )
    assert result.added_count == 1
    assert f.is_file()
    assert result.deleted_inputs == []


def test_delete_sources_removes_added_keeps_failures(dummy_bottle, tmp_path, monkeypatch):
    source = tmp_path / "incoming"
    ok = source / "solo" / "ok.png"
    bad = source / "solo" / "bad.png"
    _png(ok, (6, 6, 6))
    _png(bad, (7, 7, 7))

    def flaky(bottle, src, user_id=2):
        if Path(src).name == "bad.png":
            raise RuntimeError("boom")
        return add_image(bottle, src, user_id=user_id)

    monkeypatch.setattr("imgdb_app.import_folder.add_image", flaky)
    result = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("solo", True)],
        delete_sources=True,
        user_id=1,
    )
    assert result.added_count == 1
    assert len(result.errors) == 1
    assert not ok.exists()
    assert bad.is_file()
    assert result.delete_errors == []


def test_delete_sources_keeps_skipped_duplicates(dummy_bottle, tmp_path: Path):
    source = tmp_path / "incoming"
    dup = source / "solo" / "dup.png"
    fresh = source / "solo" / "fresh.png"
    _png(dup, (8, 8, 8))
    _png(fresh, (9, 9, 9))
    import_folder(
        dummy_bottle,
        source,
        segment_checks=[("solo", True)],
        exclude_paths=[fresh],
        user_id=1,
    )
    assert dup.is_file()
    again = import_folder(
        dummy_bottle,
        source,
        segment_checks=[("solo", True)],
        on_duplicate="skip",
        delete_sources=True,
        user_id=1,
    )
    assert again.added_count == 1
    assert len(again.skipped_dup) == 1
    assert dup.is_file()
    assert not fresh.exists()


def test_successful_input_paths_skips_errors_and_duplicates():
    ok = Path("/tmp/ok.png")
    tagged = Path("/tmp/tagged.png")
    dup = Path("/tmp/dup.png")
    bad = Path("/tmp/bad.png")
    partial = Path("/tmp/partial.png")
    result = ImportResult(
        added=[(ok, 1, ["a"]), (partial, 3, [])],
        tagged_existing=[(tagged, 4, ["b"])],
        skipped_dup=[(dup, 2)],
        errors=[(bad, "nope"), (partial, "added as 3 but tags failed")],
    )
    assert successful_input_paths(result) == [ok, tagged]


def test_delete_imported_inputs_refuses_outside_and_bottle(dummy_bottle, tmp_path: Path):
    source = tmp_path / "incoming"
    source.mkdir()
    outside = tmp_path / "outside.png"
    _png(outside, (7, 1, 1))
    stored = dummy_bottle.conn.execute("SELECT hash FROM images LIMIT 1").fetchone()[0]
    library_file = dummy_bottle.file_for(stored)
    assert library_file.is_file()
    refused = delete_imported_inputs(
        source,
        [outside, library_file],
        protect_roots=[dummy_bottle.base, dummy_bottle.images_dir],
    )
    assert outside.is_file()
    assert library_file.is_file()
    assert refused.deleted == []
    assert len(refused.errors) == 2

    inside = dummy_bottle.base / "loose"
    loose = inside / "a.png"
    _png(loose, (7, 2, 2))
    blocked = delete_imported_inputs(
        inside, [loose], protect_roots=[dummy_bottle.base]
    )
    assert loose.is_file()
    assert blocked.deleted == []
    assert blocked.errors

    target = tmp_path / "target.png"
    _png(target, (7, 3, 3))
    link = source / "link.png"
    link.symlink_to(target)
    removed = delete_imported_inputs(source, [link])
    assert not link.exists()
    assert target.is_file()
    assert removed.deleted == [link]
