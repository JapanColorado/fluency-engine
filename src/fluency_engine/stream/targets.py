"""Choosing target items for an episode.

Candidates are lexemes at the edge of the learner's knowledge (posterior P(know)
between ~0.05 and ~0.6), ranked by usefulness (frequency in everyday registers).
The generator LLM is given a pool and chooses the ones that fit the topic, so the
targets are both high-utility and topically coherent. Recently introduced items
that are still weak are re-woven as "re-meet" items for spaced re-encounters.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from datetime import timedelta

from ..db import utcnow
from ..model.knowledge import logit

CONTENT_POS = ("名詞", "動詞", "形容詞", "形状詞", "副詞", "連体詞", "接続詞", "代名詞")


@dataclass
class Candidate:
    key: str
    lemma: str
    reading: str
    pos0: str
    rank: int
    p: float
    gloss_en: str
    remeet: bool = False

    def line(self) -> str:
        tag = " [re-meet: introduced recently, use once or twice]" if self.remeet else ""
        reading = f"（{self.reading}）" if self.reading != self.lemma else ""
        return f"- {self.lemma}{reading} [{self.pos0}] — {self.gloss_en.split(';')[0]}{tag}"

    def to_dict(self) -> dict:
        return {"key": self.key, "lemma": self.lemma, "reading": self.reading, "pos": self.pos0,
                "rank": self.rank, "p": round(self.p, 3), "gloss_en": self.gloss_en, "remeet": self.remeet}


def recent_targets(conn, days: int = 14) -> dict[str, str]:
    """key -> ISO time of the episode that last targeted it."""
    since = (utcnow() - timedelta(days=days)).isoformat()
    out: dict[str, str] = {}
    for created, targets_json in conn.execute(
        "SELECT created_at, targets_json FROM content WHERE kind='episode' AND created_at >= ? "
        "AND status != 'rejected' ORDER BY created_at", (since,)
    ):
        for t in json.loads(targets_json):
            out[t["key"]] = created
    return out


def candidate_pool(app, n: int = 40, *, seed: int | None = None, p_lo: float = 0.05,
                   p_hi: float = 0.6) -> list[Candidate]:
    model, lex = app.model, app.lexicon
    rng = random.Random(seed)
    a, th = model.a, model.ability.theta
    # Rank window that can contain p in [p_lo, p_hi] under the prior (posterior may differ).
    lo_rank = max(30, int(math.exp(th - logit(p_hi + 0.25) / a)))
    hi_rank = int(math.exp(th + logit(1 - p_lo) / a + 0.5))
    recent = recent_targets(app.conn)
    rows = lex._conn().execute(
        "SELECT key, lemma, reading, pos0, rank, gloss_en, counts_json FROM lexeme "
        "WHERE rank BETWEEN ? AND ? AND is_proper = 0 AND is_function = 0 AND gloss_en IS NOT NULL "
        f"AND pos0 IN ({','.join('?' * len(CONTENT_POS))})",
        (lo_rank, hi_rank, *CONTENT_POS),
    ).fetchall()
    cands: list[tuple[float, Candidate]] = []
    for r in rows:
        counts = json.loads(r["counts_json"])
        cd = counts.get("cd", {})
        # Require everyday evidence: seen in subtitles or web text, not only Wikipedia.
        if cd.get("subs", 0) + cd.get("web", 0) < 5:
            continue
        if len(r["lemma"]) == 1 and r["pos0"] == "名詞" and not r["lemma"].isascii():
            # single-kanji nouns are often parse fragments; keep only frequent ones
            if r["rank"] > 3000:
                continue
        if r["key"] in recent:
            continue
        st = model.items.get(r["key"])
        if st and st.status in ("known", "ignored"):
            continue
        # Skip rare readings of common spellings (行く read ゆく): the tokenizer will usually
        # read the generated text the common way, and the learner already knows the word.
        sibling = lex._conn().execute(
            "SELECT MIN(rank) FROM lexeme WHERE lemma = ? AND key != ?", (r["lemma"], r["key"])).fetchone()[0]
        if sibling and sibling * 5 < r["rank"]:
            continue
        p = model.p_known(r["key"])
        if not (p_lo <= p <= p_hi):
            continue
        score = -math.log(r["rank"]) + rng.gauss(0, 0.35)
        cands.append((score, Candidate(r["key"], r["lemma"], r["reading"], r["pos0"], r["rank"], p,
                                       r["gloss_en"])))
    cands.sort(key=lambda x: -x[0])
    pool: list[Candidate] = []
    noun_cap = int(n * 0.6)
    nouns = 0
    for _, c in cands:
        if c.pos0 == "名詞":
            if nouns >= noun_cap:
                continue
            nouns += 1
        pool.append(c)
        if len(pool) >= n:
            break
    return pool


def remeet_items(app, n: int = 3) -> list[Candidate]:
    """Targets from the last week that are still weak: meet them again in new contexts."""
    out: list[Candidate] = []
    recent = recent_targets(app.conn, days=7)
    for key in sorted(recent, key=lambda k: recent[k]):
        info = app.lexicon.get(key)
        p = app.model.p_known(key)
        if p < 0.85 and info.gloss_en:
            out.append(Candidate(key, info.lemma, info.reading, info.pos0, info.rank or 0, p,
                                 info.gloss_en, remeet=True))
        if len(out) >= n:
            break
    return out


def safe_rank(app, p: float = 0.85) -> int:
    """Frequency rank up to which the learner knows words with probability ≥ p (prior)."""
    return int(math.exp(app.model.ability.theta - logit(p) / app.model.a))
