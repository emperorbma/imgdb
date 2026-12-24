from pathlib import Path

from PIL import Image

from imgdb_app.filename_tags import (
    checked_filename_tags,
    parse_filename_tags,
    suggest_filename_checks,
)
from imgdb_app.files import get_image
from imgdb_app.import_folder import import_one_file
from imgdb_app.search import tags_for_image


def _png(path: Path, color: tuple[int, int, int] = (1, 2, 3)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), color).save(path)


def test_yande_filename_drops_board_and_id():
    parsed = parse_filename_tags(
        "yande.re 428425 adachi_shingo heels pantyhose sword "
        "sword_art_online thighhighs.jpg"
    )
    assert parsed.board_style is True
    assert parsed.tags == (
        "adachi_shingo",
        "heels",
        "pantyhose",
        "sword",
        "sword_art_online",
        "thighhighs",
    )


def test_yande_filename_keeps_parentheses_and_decodes_spaces():
    parsed = parse_filename_tags(
        "yande.re%20444116%20amaduyu_tatsuki%20kuon_(utawarerumono)%20tail.jpg"
    )
    assert parsed.board_style is True
    assert parsed.tags == (
        "amaduyu_tatsuki",
        "kuon_(utawarerumono)",
        "tail",
    )


def test_numeric_id_dump_without_board_prefix():
    parsed = parse_filename_tags("444116 animal_ears tail utawarerumono.png")
    assert parsed.board_style is True
    assert parsed.tags == ("animal_ears", "tail", "utawarerumono")


def test_plain_filename_still_yields_tokens():
    parsed = parse_filename_tags("vacation_shot.png")
    assert parsed.board_style is False
    assert parsed.tags == ("vacation", "shot")
    checks = suggest_filename_checks("vacation_shot.png")
    assert checks == [("vacation", False), ("shot", False)]


def test_plain_spaced_filename_splits_on_spaces():
    parsed = parse_filename_tags("my photo.png")
    assert parsed.board_style is False
    assert parsed.tags == ("my", "photo")


def test_md5_filename_is_one_token_not_board_tags():
    digest = "4a4b0d7fead3578ced602c860a7e7635"
    parsed = parse_filename_tags(f"{digest}.png")
    assert parsed.board_style is False
    assert parsed.tags == (digest,)
    assert suggest_filename_checks(f"{digest}.png") == [(digest, False)]


def test_board_style_suggestions_start_on():
    checks = suggest_filename_checks("yande.re 1 solo long_hair.jpg")
    assert checks == [("solo", True), ("long_hair", True)]
    assert checked_filename_tags(checks) == ["solo", "long_hair"]
    checks[1] = ("long_hair", False)
    assert checked_filename_tags(checks) == ["solo"]


def test_redo_parse_reads_the_same_filename_again():
    name = "yande.re 9 fox_girl solo.png"
    first = suggest_filename_checks(name)
    second = suggest_filename_checks(name)
    assert first == second == [("fox_girl", True), ("solo", True)]


def test_import_one_file_applies_checked_tags(dummy_bottle, tmp_path: Path):
    path = tmp_path / "yande.re 12 solo long_hair.png"
    _png(path, (20, 30, 40))
    result = import_one_file(
        dummy_bottle,
        path,
        tags=["solo", "long_hair"],
        user_id=1,
    )
    assert result.added_count == 1
    iid = result.added[0][1]
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == path.name
    names = [t[3] for t in tags_for_image(dummy_bottle, iid)]
    assert names == ["long_hair", "solo"]


def test_import_one_file_without_tags(dummy_bottle, tmp_path: Path):
    path = tmp_path / "plain.png"
    _png(path, (21, 31, 41))
    result = import_one_file(dummy_bottle, path, user_id=1)
    assert result.added_count == 1
    iid = result.added[0][1]
    assert tags_for_image(dummy_bottle, iid) == []
    rec = get_image(dummy_bottle, iid)
    assert rec is not None
    assert rec["filename"] == "plain.png"


def test_import_one_file_duplicate_skip_and_tag(dummy_bottle, tmp_path: Path):
    path = tmp_path / "yande.re 3 solo.png"
    _png(path, (22, 32, 42))
    first = import_one_file(dummy_bottle, path, tags=["solo"], user_id=1)
    assert first.added_count == 1
    skipped = import_one_file(
        dummy_bottle, path, tags=["extra"], on_duplicate="skip", user_id=1
    )
    assert skipped.added_count == 0
    assert len(skipped.skipped_dup) == 1
    iid = first.added[0][1]
    assert [t[3] for t in tags_for_image(dummy_bottle, iid)] == ["solo"]
    tagged = import_one_file(
        dummy_bottle, path, tags=["extra"], on_duplicate="tag", user_id=1
    )
    assert tagged.tagged_existing_count == 1
    assert [t[3] for t in tags_for_image(dummy_bottle, iid)] == ["extra", "solo"]
