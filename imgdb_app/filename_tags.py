"""Parse tag suggestions from an image-board filename. No network."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

# Longest prefixes first so ``konachan.com`` wins over ``konachan``.
_BOARD_PREFIXES = (
    "chan.sankakucomplex.com",
    "idol.sankakucomplex.com",
    "sankakucomplex.com",
    "danbooru.donmai.us",
    "lolibooru.moe",
    "konachan.com",
    "konachan.net",
    "safebooru.org",
    "gelbooru.com",
    "hypnohub.net",
    "xbooru.com",
    "rule34.xxx",
    "e621.net",
    "e926.net",
    "tbib.org",
    "yande.re",
    "danbooru",
    "gelbooru",
    "safebooru",
    "konachan",
    "sankaku",
)

_MD5_RE = re.compile(r"^[0-9a-f]{32}$")
_SPLIT_PLAIN = re.compile(r"[_\-.]+")


@dataclass(frozen=True)
class FilenameTagParse:
    """Tokens taken from one filename, plus whether it looked like a board dump."""

    tags: tuple[str, ...]
    board_style: bool
    stem: str


def _stem_text(filename: str) -> str:
    name = Path(str(filename)).name
    stem = Path(name).stem
    text = unquote(stem).replace("+", " ")
    return " ".join(text.split())


def _strip_board_prefix(text: str) -> tuple[str, bool]:
    lower = text.lower()
    for prefix in _BOARD_PREFIXES:
        if lower == prefix:
            return "", True
        for sep in (" - ", " – ", ": ", " ", "-"):
            head = prefix + sep
            if lower.startswith(head):
                return text[len(head) :].lstrip(" -–:"), True
    return text, False


def _clean_token(raw: str) -> str:
    return raw.strip().strip(".,;:").lower()


def _dedupe(tokens: list[str]) -> tuple[str, ...]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in tokens:
        name = _clean_token(raw)
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def _plain_tokens(text: str) -> list[str]:
    """Whitespace tokens, or underscore/hyphen pieces when the stem is one word."""
    parts = text.split()
    if len(parts) >= 2:
        return parts
    if not parts:
        return []
    only = parts[0]
    if _MD5_RE.match(only.lower()):
        return [only]
    split = [p for p in _SPLIT_PLAIN.split(only) if p]
    return split if len(split) >= 2 else parts


def parse_filename_tags(filename: str) -> FilenameTagParse:
    """Read tag tokens from ``filename``. Does not open the file or the network.

    Board dumps such as ``yande.re 123456 tag_a tag_b.jpg`` drop the board
    name and post id, then split the rest on spaces so underscores stay
    inside a tag. Other names still yield whatever tokens the parser can
    split out.
    """
    stem = _stem_text(filename)
    rest, board = _strip_board_prefix(stem)
    parts = rest.split() if rest else []
    if parts and parts[0].isdigit():
        # ``yande.re 123 tags`` or a bare ``123 tag_a tag_b`` dump.
        if board or len(parts) >= 3:
            board = True
            parts = parts[1:]
    if board:
        tags = _dedupe(parts)
    else:
        tags = _dedupe(_plain_tokens(stem))
    return FilenameTagParse(tags=tags, board_style=board, stem=stem)


def suggest_filename_checks(filename: str) -> list[tuple[str, bool]]:
    """Checklist rows: board-style tags start on; other tokens start off."""
    parsed = parse_filename_tags(filename)
    default_on = parsed.board_style
    return [(name, default_on) for name in parsed.tags]


def checked_filename_tags(checks: list[tuple[str, bool]]) -> list[str]:
    """Names the user left checked, in checklist order."""
    out: list[str] = []
    seen: set[str] = set()
    for name, checked in checks:
        key = _clean_token(name)
        if not checked or not key or key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out
