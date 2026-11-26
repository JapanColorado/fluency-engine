"""Pseudo-word generation for the yes/no vocabulary test.

Yes/no tests (LexTALE-style) need plausible non-words to estimate how often the
learner says "yes" to words they don't know. For Japanese the most plausible
non-word is a two-kanji compound built from two real compounds of similar
frequency: take the first kanji of one and the second kanji of the other.

A candidate is rejected if the bigram occurs *anywhere* in the frequency corpora
(~100M characters), appears inside any JMdict headword, or is a Sudachi dictionary
entry. This is a much stronger non-word check than dictionary lookup alone.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable

from ..nlp.kana import is_kanji
from .frequency import FrequencyRow


def _kk_compounds(rows: Iterable[FrequencyRow], max_rank: int) -> list[tuple[str, int]]:
    out = []
    for r in rows:
        if r.rank > max_rank:
            break
        lemma, _reading, pos0 = r.key.removeprefix("lex:").split("|", 2)
        if pos0 != "名詞" or "固有名詞" in r.pos_detail:
            continue
        if len(lemma) == 2 and is_kanji(lemma[0]) and is_kanji(lemma[1]) and lemma[0] != lemma[1]:
            out.append((lemma, r.rank))
    return out


def generate_pseudowords(
    rows: list[FrequencyRow],
    corpus_bigrams: set[str],
    jmdict_forms: Iterable[str],
    sudachi_lookup=None,
    *,
    n: int = 800,
    max_rank: int = 40000,
    band_width: float = 0.35,
    seed: int = 1234,
) -> list[tuple[str, int]]:
    """Return ``[(form, level_rank)]`` where level_rank is the rank band it imitates."""
    rng = random.Random(seed)
    compounds = _kk_compounds(rows, max_rank)
    if len(compounds) < 50:
        raise ValueError("not enough two-kanji compounds to build pseudo-words")
    jm_bigrams: set[str] = set()
    for form in jmdict_forms:
        for i in range(len(form) - 1):
            jm_bigrams.add(form[i : i + 2])
    real = {c for c, _ in compounds}
    out: dict[str, int] = {}
    log_ranks = [math.log(r) for _, r in compounds]
    attempts = 0
    while len(out) < n and attempts < n * 200:
        attempts += 1
        i = rng.randrange(len(compounds))
        lo, hi = log_ranks[i] - band_width, log_ranks[i] + band_width
        j = rng.randrange(len(compounds))
        if not (lo <= log_ranks[j] <= hi):
            continue
        a, b = compounds[i][0], compounds[j][0]
        cand = a[0] + b[1]
        if cand[0] == cand[1] or cand in real or cand in out:
            continue
        if cand in corpus_bigrams or cand in jm_bigrams:
            continue
        if sudachi_lookup is not None and sudachi_lookup(cand):
            continue
        out[cand] = int(math.exp((log_ranks[i] + log_ranks[j]) / 2))
    return sorted(out.items(), key=lambda x: x[1])
