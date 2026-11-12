from pathlib import Path

from PIL import Image

from imgdb_app.files import get_image
from imgdb_app.import_folder import (
    import_folder,
    path_tags,
    plan_import,
    suggest_segment_checks,
    tags_from_checklist,
)
from imgdb_app.search import tags_for_image


def _png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (1, 2, 3)).save(path)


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
