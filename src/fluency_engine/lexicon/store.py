"""Read-only runtime access to ``lexicon.sqlite``."""

from __future__ import annotations

import json
import math
import random
import sqlite3
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..db import connect
from ..nlp.kana import is_all_katakana, kanji_in
from ..nlp.tokenizer import FUNCTION_POS0, parse_key
from .build import gloss_summary, match_entry_ids


@dataclass(frozen=True, slots=True)
class LexemeInfo:
    key: str
    lemma: str
    reading: str
    pos0: str
    rank: int | None  # None = not in the frequency list (rare/unseen)
    per_million: float
    is_proper: bool
    is_function: bool
    is_loan: bool
    n_kanji: int
    jmdict_ids: tuple[int, ...]
    gloss_en: str | None
    parts: tuple[str, ...] = ()
    jlpt: int | None = None  # 5 = N5 (easiest) … 1 = N1

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "lemma": self.lemma,
            "reading": self.reading,
            "pos": self.pos0,
            "rank": self.rank,
            "gloss_en": self.gloss_en,
            "proper": self.is_proper,
            "jlpt": self.jlpt,
        }


class Lexicon:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(
                f"{self.path} not found. Run `fe data fetch` then `fe data build` first."
            )
        self._local = threading.local()
        c = self._conn()
        self.max_rank: int = c.execute("SELECT COALESCE(MAX(rank), 1) FROM lexeme").fetchone()[0]
        self.meta = {r[0]: r[1] for r in c.execute("SELECT key, value FROM meta")}
        self._cache: dict[str, LexemeInfo] = {}
        self._lock = threading.Lock()

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = connect(self.path, readonly=True)
            self._local.conn = c
        return c

    # ---- lookups -----------------------------------------------------------------
    def get(self, key: str) -> LexemeInfo:
        info = self._cache.get(key)
        if info is not None:
            return info
        row = self._conn().execute("SELECT * FROM lexeme WHERE key = ?", (key,)).fetchone()
        jl = self._conn().execute("SELECT level FROM jlpt_word WHERE key = ?", (key,)).fetchone()
        jlpt = jl[0] if jl else None
        if row is not None:
            info = LexemeInfo(
                key=key,
                lemma=row["lemma"],
                reading=row["reading"],
                pos0=row["pos0"],
                rank=row["rank"],
                per_million=row["per_million"],
                is_proper=bool(row["is_proper"]),
                is_function=bool(row["is_function"]),
                is_loan=bool(row["is_loan"]),
                n_kanji=row["n_kanji"],
                jmdict_ids=tuple(int(x) for x in (row["jmdict_ids"] or "").split(",") if x),
                gloss_en=row["gloss_en"],
                parts=tuple((row["parts"] or "").split(",")) if row["parts"] else (),
                jlpt=jlpt,
            )
        else:
            lemma, reading, pos0 = parse_key(key)
            ids = tuple(match_entry_ids(self._conn(), lemma, reading, pos0))
            gloss = gloss_summary(self.senses(ids[0]), pos0) if ids else None
            from ..nlp.tokenizer import get_tokenizer

            info = LexemeInfo(
                key=key,
                lemma=lemma,
                reading=reading,
                pos0=pos0,
                parts=tuple(get_tokenizer().parts(lemma)),
                jlpt=jlpt,
                rank=None,
                per_million=0.0,
                is_proper=False,
                is_function=pos0 in FUNCTION_POS0,
                is_loan=is_all_katakana(lemma),
                n_kanji=len(kanji_in(lemma)),
                jmdict_ids=ids,
                gloss_en=gloss,
            )
        with self._lock:
            if len(self._cache) > 200_000:
                self._cache.clear()
            self._cache[key] = info
        return info

    def resolve_part(self, key: str) -> LexemeInfo:
        """A compound part keyed in split mode A may carry a different POS than the mode-B
        key in the frequency list (何: 名詞 vs 代名詞); fall back to the best-ranked lexeme
        with the same lemma and reading."""
        info = self.get(key)
        if info.rank is not None:
            return info
        row = self._conn().execute(
            "SELECT key FROM lexeme WHERE lemma = ? AND reading = ? ORDER BY rank LIMIT 1",
            (info.lemma, info.reading)).fetchone()
        return self.get(row[0]) if row else info

    def effective_rank(self, info: LexemeInfo) -> float:
        """Rank used for difficulty; unseen words are treated as rarer than anything listed."""
        return float(info.rank) if info.rank else self.max_rank * 1.5

    @lru_cache(maxsize=20_000)  # noqa: B019 - one Lexicon per process
    def senses(self, entry_id: int) -> list[dict]:
        row = self._conn().execute(
            "SELECT senses_json FROM jmdict_entry WHERE id = ?", (entry_id,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def entry(self, entry_id: int) -> dict | None:
        row = self._conn().execute("SELECT * FROM jmdict_entry WHERE id = ?", (entry_id,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "kanji": json.loads(row["kanji_json"]),
            "readings": json.loads(row["readings_json"]),
            "senses": json.loads(row["senses_json"]),
            "common": bool(row["common"]),
        }

    def is_dictionary_form(self, form: str) -> bool:
        return (
            self._conn().execute("SELECT 1 FROM jmdict_form WHERE form = ? LIMIT 1", (form,)).fetchone()
            is not None
        )

    # ---- sampling (placement test, distractors) --------------------------------------
    def testable_near_rank(
        self, rank: float, rng: random.Random, width: float = 0.15, n: int = 1, exclude=()
    ) -> list[LexemeInfo]:
        """Sample testable words (non-proper content words with a JMdict gloss) near a rank."""
        lo = max(1, int(rank * math.exp(-width)))
        hi = max(lo + 20, int(rank * math.exp(width)))
        rows = self._conn().execute(
            "SELECT key FROM lexeme WHERE rank BETWEEN ? AND ? AND is_proper = 0 AND is_function = 0 "
            "AND gloss_en IS NOT NULL AND pos0 IN ('名詞','動詞','形容詞','形状詞','副詞','連体詞','接続詞','感動詞','代名詞')",
            (lo, hi),
        ).fetchall()
        keys = [r[0] for r in rows if r[0] not in exclude]
        rng.shuffle(keys)
        out: list[LexemeInfo] = []
        for k in keys:
            info = self.get(k)
            # Hiragana-only nouns are ambiguous out of context (たか: 高? 鷹?) — bad test items.
            if info.pos0 == "名詞" and all("\u3041" <= c <= "\u309f" for c in info.lemma):
                continue
            out.append(info)
            if len(out) >= n:
                break
        return out

    def pseudowords(self) -> list[tuple[str, int]]:
        return [(r[0], r[1]) for r in self._conn().execute("SELECT form, level_rank FROM pseudoword")]

    def top_keys(self, limit: int) -> list[str]:
        return [r[0] for r in self._conn().execute("SELECT key FROM lexeme ORDER BY rank LIMIT ?", (limit,))]

    def iter_ranked(self, max_rank: int | None = None):
        q = ("SELECT l.key, l.rank, l.is_proper, l.is_function, l.is_loan, l.n_kanji, l.pos0, j.level "
             "FROM lexeme l LEFT JOIN jlpt_word j ON j.key = l.key")
        if max_rank:
            q += f" WHERE l.rank <= {int(max_rank)}"
        yield from self._conn().execute(q)
