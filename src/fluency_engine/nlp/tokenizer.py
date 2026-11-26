"""Sudachi-based tokenization with stable lexeme keys.

Every component (frequency counts, the knowledge model, Anki import, coverage of
generated text) identifies words by the same key, derived from Sudachi split mode B:

    lex:<normalized_form>|<lemma reading in hiragana>|<coarse POS>

e.g. 分からなかった → ``lex:分かる|わかる|動詞``. Normalisation folds spelling
variants (分る/わかる/分かる) and the reading separates true homographs that
Sudachi distinguishes (方: ほう vs かた).
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from functools import lru_cache

from sudachipy import Dictionary, SplitMode

from .kana import furigana_segments, has_japanese, is_all_katakana, kata_to_hira

# Coarse POS classes that never count toward coverage.
_SKIP_POS0 = {"補助記号", "空白", "記号"}
FUNCTION_POS0 = {"助詞", "助動詞"}
CONTENT_POS0 = {"名詞", "動詞", "形容詞", "形状詞", "副詞", "連体詞", "接続詞", "感動詞", "代名詞"}

_MAX_CHUNK = 4000  # Sudachi rejects inputs above ~49k bytes; stay well under.
_SPLIT_RE = re.compile(r"(?<=[。！？!?\n])")


def make_key(lemma: str, reading: str, pos0: str) -> str:
    return f"lex:{lemma}|{reading}|{pos0}"


def parse_key(key: str) -> tuple[str, str, str]:
    body = key.removeprefix("lex:")
    lemma, reading, pos0 = body.split("|", 2)
    return lemma, reading, pos0


@dataclass(slots=True)
class Token:
    surface: str
    begin: int
    end: int
    lemma: str  # Sudachi normalized form
    reading: str  # hiragana reading of the lemma
    surface_reading: str  # hiragana reading of the surface
    pos: tuple[str, ...]
    is_oov: bool

    @property
    def pos0(self) -> str:
        return self.pos[0]

    @property
    def key(self) -> str:
        return make_key(self.lemma, self.reading, self.pos0)

    @property
    def is_proper(self) -> bool:
        return len(self.pos) > 1 and self.pos[1] == "固有名詞"

    @property
    def is_number(self) -> bool:
        return len(self.pos) > 1 and self.pos[1] == "数詞"

    @property
    def is_function(self) -> bool:
        return self.pos0 in FUNCTION_POS0

    @property
    def countable(self) -> bool:
        """Whether the token counts toward coverage (running words)."""
        if self.pos0 in _SKIP_POS0 or self.is_number:
            return False
        return has_japanese(self.surface)

    @property
    def is_loanword_like(self) -> bool:
        return is_all_katakana(self.lemma)

    def ruby(self) -> list[tuple[str, str | None]]:
        return furigana_segments(self.surface, self.surface_reading)

    def to_dict(self) -> dict:
        return {
            "s": self.surface,
            "b": self.begin,
            "e": self.end,
            "key": self.key,
            "lemma": self.lemma,
            "reading": self.reading,
            "sr": self.surface_reading,
            "pos": "-".join(p for p in self.pos if p != "*"),
            "count": self.countable,
            "proper": self.is_proper,
        }


class Tokenizer:
    """Thread-safe wrapper (Sudachi tokenizers are not shareable across threads)."""

    def __init__(self, dict_name: str = "core") -> None:
        self._dict = Dictionary(dict=dict_name)
        self._local = threading.local()

    def _tok(self):
        t = getattr(self._local, "tok", None)
        if t is None:
            t = self._dict.tokenizer(mode=SplitMode.B)
            self._local.tok = t
        return t

    def _tok_a(self):
        t = getattr(self._local, "tok_a", None)
        if t is None:
            t = self._dict.tokenizer(mode=SplitMode.A)
            self._local.tok_a = t
        return t

    def parts(self, word: str) -> list[str]:
        """Keys of the shortest units (split mode A) of a word, or [] if it is atomic.

        帰り道 → [帰り, 道]; 何枚 → [何, 枚]. Used for compound transparency.
        """
        out = []
        for m in self._tok_a().tokenize(word):
            if not has_japanese(m.surface()) or m.part_of_speech()[0] in _SKIP_POS0:
                continue
            nm = m.normalized_form_morpheme()
            reading = nm.reading_form() if nm is not None and not m.is_oov() else m.reading_form()
            out.append(make_key(m.normalized_form(), kata_to_hira(reading), m.part_of_speech()[0]))
        return out if len(out) > 1 else []

    def _chunks(self, text: str) -> list[tuple[int, str]]:
        if len(text) <= _MAX_CHUNK:
            return [(0, text)]
        out, offset, buf = [], 0, ""
        for piece in _SPLIT_RE.split(text):
            if len(buf) + len(piece) > _MAX_CHUNK and buf:
                out.append((offset, buf))
                offset += len(buf)
                buf = ""
            while len(piece) > _MAX_CHUNK:  # pathological: no sentence breaks
                out.append((offset, piece[:_MAX_CHUNK]))
                offset += _MAX_CHUNK
                piece = piece[_MAX_CHUNK:]
            buf += piece
        if buf:
            out.append((offset, buf))
        return out

    def tokenize(self, text: str) -> list[Token]:
        tokens: list[Token] = []
        tok = self._tok()
        for offset, chunk in self._chunks(text):
            for m in tok.tokenize(chunk):
                surface = m.surface()
                if not surface:
                    continue
                pos = tuple(m.part_of_speech())
                lemma = m.normalized_form() or m.dictionary_form() or surface
                lemma_reading = ""
                if not m.is_oov():
                    nm = m.normalized_form_morpheme()
                    if nm is not None:
                        lemma_reading = nm.reading_form()
                surface_reading = m.reading_form() or surface
                if not lemma_reading:
                    lemma_reading = surface_reading if lemma == surface else lemma
                tokens.append(
                    Token(
                        surface=surface,
                        begin=offset + m.begin(),
                        end=offset + m.end(),
                        lemma=lemma,
                        reading=kata_to_hira(lemma_reading),
                        surface_reading=kata_to_hira(surface_reading),
                        pos=pos,
                        is_oov=m.is_oov(),
                    )
                )
        return tokens

    def dictionary_keys(self, word: str) -> list[str]:
        """All lexeme keys whose dictionary entry has exactly this surface (no analysis)."""
        keys: list[str] = []
        for m in self._dict.lookup(word):
            nm = m.normalized_form_morpheme()
            reading = nm.reading_form() if nm is not None else m.reading_form()
            k = make_key(m.normalized_form(), kata_to_hira(reading), m.part_of_speech()[0])
            if k not in keys:
                keys.append(k)
        return keys

    def lookup(self, word: str) -> bool:
        return len(self._dict.lookup(word)) > 0

    def lemma_key(self, word: str) -> str | None:
        """Key for a dictionary-form word typed by a human (Anki field, target list).

        Returns the key of the single content token, or the first content token if
        Sudachi splits the word (e.g. a compound it doesn't list).
        """
        toks = [t for t in self.tokenize(word.strip()) if t.countable]
        if not toks:
            return None
        if len(toks) == 1:
            return toks[0].key
        content = [t for t in toks if t.pos0 in CONTENT_POS0]
        return (content[0] if content else toks[0]).key


@lru_cache(maxsize=1)
def get_tokenizer() -> Tokenizer:
    return Tokenizer()


def split_sentences(text: str) -> list[str]:
    """Split Japanese text into sentences, keeping closing quotes with their sentence."""
    out: list[str] = []
    buf = ""
    closers = "」』）)】"
    i = 0
    while i < len(text):
        c = text[i]
        buf += c
        if c in "。！？!?\n":
            while i + 1 < len(text) and text[i + 1] in closers:
                i += 1
                buf += text[i]
            if buf.strip():
                out.append(buf.strip())
            buf = ""
        i += 1
    if buf.strip():
        out.append(buf.strip())
    return out
