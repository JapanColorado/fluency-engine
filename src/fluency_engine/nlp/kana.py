"""Small script utilities for Japanese text."""

from __future__ import annotations

import re

_KATA_START, _KATA_END = 0x30A1, 0x30F6
_OFFSET = 0x60


def kata_to_hira(s: str) -> str:
    return "".join(
        chr(ord(c) - _OFFSET) if _KATA_START <= ord(c) <= _KATA_END else c for c in s
    )


def hira_to_kata(s: str) -> str:
    return "".join(
        chr(ord(c) + _OFFSET) if _KATA_START - _OFFSET <= ord(c) <= _KATA_END - _OFFSET else c
        for c in s
    )


def is_kanji(c: str) -> bool:
    o = ord(c)
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF or c in "々〆ヶ"


def is_hiragana(c: str) -> bool:
    return 0x3041 <= ord(c) <= 0x309F


def is_katakana(c: str) -> bool:
    return 0x30A0 <= ord(c) <= 0x30FF or c == "ー"


def has_kanji(s: str) -> bool:
    return any(is_kanji(c) for c in s)


def kanji_in(s: str) -> list[str]:
    return [c for c in s if is_kanji(c)]


def is_all_katakana(s: str) -> bool:
    return bool(s) and all(is_katakana(c) for c in s)


def is_all_kana(s: str) -> bool:
    return bool(s) and all(is_hiragana(c) or is_katakana(c) for c in s)


def has_japanese(s: str) -> bool:
    return any(is_kanji(c) or is_hiragana(c) or is_katakana(c) for c in s)


def furigana_segments(surface: str, reading: str) -> list[tuple[str, str | None]]:
    """Split a token into (text, ruby) segments so only kanji runs carry readings.

    ``furigana_segments("話し合っ", "はなしあっ")`` →
    ``[("話", "はな"), ("し", None), ("合", "あ"), ("っ", None)]``.
    Falls back to a single segment when the reading can't be aligned.
    """
    reading = kata_to_hira(reading)
    if not has_kanji(surface):
        return [(surface, None)]
    runs: list[tuple[str, bool]] = []
    for c in surface:
        k = is_kanji(c)
        if runs and runs[-1][1] == k:
            runs[-1] = (runs[-1][0] + c, k)
        else:
            runs.append((c, k))
    pattern = "".join("(.+?)" if k else re.escape(kata_to_hira(t)) for t, k in runs)
    m = re.fullmatch(pattern, reading)
    if not m:
        return [(surface, reading)]
    out: list[tuple[str, str | None]] = []
    gi = 1
    for t, k in runs:
        if k:
            out.append((t, m.group(gi)))
            gi += 1
        else:
            out.append((t, None))
    return out
