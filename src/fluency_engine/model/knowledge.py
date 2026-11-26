"""The learner knowledge model.

Every lexeme w has a frequency-based prior

    P(know w) = σ(a · (θ − b_w)),   b_w = ln(rank_w) + Δ_w

where θ (placement ability, on the ln-rank scale) is "the rank at which you know
half the words" and Δ_w adjusts for features (katakana loanwords are easier for an
English speaker). Direct evidence then moves individual items away from the prior:

* FSRS cards (from Anki import or Echo): recall probability R(t) from the card's
  memory state, turned into an in-context recognition probability.
* Evidence events (gloss taps, "I know this", placement answers, comprehension
  checks) are added in log-odds space as log-likelihood ratios.

Receptive and productive knowledge are tracked separately; the productive prior
uses θ shifted down by ``PRODUCTIVE_GAP`` (production lags recognition).

The constants below are reasoned defaults, not fitted values. ``fit`` (roadmap)
will re-estimate a, Δ and the evidence weights from your own logs.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from fsrs import Card, Scheduler

from ..db import get_meta, iso, set_meta, utcnow
from ..lexicon.store import LexemeInfo, Lexicon
from ..nlp.tokenizer import Token

PRODUCTIVE_GAP = 1.2  # ln-rank units (~3.3x): productive frontier vs receptive
# Curriculum prior: effective rank of JLPT-listed words (≈ cumulative list sizes:
# N5 717, +N4 667, +N3 2140, +N2 1906, +N1 2698). Corpus frequency badly underrates
# textbook vocabulary (来月 "next month" is corpus rank ~8,000 but an N5 word).
JLPT_RANK = {5: 700, 4: 1400, 3: 3500, 2: 5500, 1: 8000}
COMPOUND_FACTOR = 0.9  # P(know compound) ≥ 0.9 × Π P(know part) (帰り道 = 帰り + 道)
LOANWORD_BONUS = 0.7  # katakana loanwords are easier to recognise for English speakers
CONTEXT_BOOST = 0.3  # share of "not recalled on a card" items still understood in context
EVIDENCE_CLAMP = 8.0
DEFAULT_THETA = math.log(3000)

# Log-likelihood ratios for evidence events (log-odds units).
EVIDENCE = {
    "gloss_tap": -1.5,  # looked it up while reading/listening: probably didn't know it
    "mark_known": 3.0,  # explicitly said "I know this"
    "mark_unknown": -3.0,
    "seen_passed": 0.25,  # appeared in a passage whose comprehension check was passed
    "seen_failed": -0.05,
    "sentence_card_mature": 0.7,  # co-occurred in a mined Anki sentence card you keep passing
}


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    z = math.exp(x)
    return z / (1 + z)


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


@dataclass
class Ability:
    theta: float
    theta_sd: float
    guess_rate: float = 0.05
    source: str = "default"


@dataclass
class ItemState:
    key: str
    rec_evidence: float = 0.0
    prod_evidence: float = 0.0
    status: str = "auto"
    exposures: int = 0
    gloss_taps: int = 0


class KnowledgeModel:
    def __init__(self, conn: sqlite3.Connection, lexicon: Lexicon, discrimination: float = 1.5,
                 desired_retention: float = 0.9) -> None:
        self.conn = conn
        self.lex = lexicon
        self.a = discrimination
        self.scheduler = Scheduler(desired_retention=desired_retention, enable_fuzzing=False)
        self.reload()

    # ---- state loading ------------------------------------------------------------
    def reload(self) -> None:
        self.ability = self._load_ability()
        self.items: dict[str, ItemState] = {}
        for r in self.conn.execute(
            "SELECT item_key, rec_evidence, prod_evidence, status, exposures, gloss_taps FROM learner_item"
        ):
            self.items[r[0]] = ItemState(r[0], r[1], r[2], r[3], r[4], r[5])
        self.cards: dict[tuple[str, str], Card] = {}
        # Suspended cards (e.g. Anki imports kept as evidence only) still inform knowledge.
        for r in self.conn.execute("SELECT item_key, direction, fsrs_json FROM card"):
            self.cards[(r[0], r[1])] = Card.from_json(r[2])

    def _load_ability(self) -> Ability:
        raw = get_meta(self.conn, "ability")
        if raw:
            import json

            d = json.loads(raw)
            return Ability(**d)
        return Ability(theta=DEFAULT_THETA, theta_sd=1.5, source="default")

    def set_ability(self, ability: Ability) -> None:
        import json

        self.ability = ability
        with self.conn:
            set_meta(self.conn, "ability", json.dumps(ability.__dict__))

    # ---- priors ---------------------------------------------------------------------
    def difficulty(self, info: LexemeInfo) -> float:
        rank = self.lex.effective_rank(info)
        if info.jlpt:
            rank = min(rank, JLPT_RANK.get(info.jlpt, rank))
        b = math.log(rank)
        if info.is_loan:
            b -= LOANWORD_BONUS
        return b

    def prior(self, info: LexemeInfo, productive: bool = False, theta: float | None = None,
              _depth: int = 0) -> float:
        th = self.ability.theta if theta is None else theta
        p = sigmoid(self.a * (th - PRODUCTIVE_GAP * productive - self.difficulty(info)))
        if info.pos0 == "感動詞" and not productive:
            p = max(p, 0.9)  # interjections (ははは, へえ) are transparent
        if info.parts and _depth == 0:
            comp = COMPOUND_FACTOR
            for part in info.parts:
                comp *= self.prior(self.lex.resolve_part(part), productive, theta, _depth=1)
            p = max(p, comp)
        return p

    # ---- posteriors -------------------------------------------------------------------
    def _card_recognition(self, key: str, direction: str, now: datetime) -> float | None:
        card = self.cards.get((key, direction))
        if card is None or card.stability is None or card.last_review is None:
            return None
        r = self.scheduler.get_card_retrievability(card, now)
        return r + (1 - r) * CONTEXT_BOOST if direction == "recognize" else r

    def p_known(self, key: str, *, productive: bool = False, now: datetime | None = None,
                info: LexemeInfo | None = None) -> float:
        info = info or self.lex.get(key)
        st = self.items.get(key)
        if info.is_proper or (st and st.status == "ignored"):
            return 0.98
        now = now or utcnow()
        direction = "produce" if productive else "recognize"
        p_card = self._card_recognition(key, direction, now)
        if p_card is None and productive:
            # A recognition card is weak evidence about production.
            rc = self._card_recognition(key, "recognize", now)
            if rc is not None:
                p_card = min(rc, self.prior(info, productive=True) + 0.3 * rc)
        ev = 0.0
        if st:
            ev = st.prod_evidence if productive else st.rec_evidence
        if p_card is not None:
            p = sigmoid(logit(p_card) + 0.5 * ev)  # evidence is dampened when a card exists
        else:
            p = sigmoid(logit(self.prior(info, productive=productive)) + ev)
        if st and st.status == "known" and not productive:
            p = max(p, 0.97)
        return p

    def token_p(self, tok: Token, now: datetime | None = None) -> float:
        if tok.is_proper:
            return 0.98
        if tok.is_oov:
            # Unknown to Sudachi: usually names or katakana coinages.
            return 0.7 if tok.is_loanword_like else 0.3
        return self.p_known(tok.key, now=now)

    # ---- evidence -----------------------------------------------------------------------
    def apply_evidence(self, key: str, event: str, *, delta: float | None = None,
                       channel: str = "rec", content_id: int | None = None,
                       source: str | None = None, commit: bool = True) -> None:
        d = EVIDENCE.get(event, 0.0) if delta is None else delta
        now = iso()
        st = self.items.get(key) or ItemState(key)
        if channel == "rec":
            st.rec_evidence = max(-EVIDENCE_CLAMP, min(EVIDENCE_CLAMP, st.rec_evidence + d))
        else:
            st.prod_evidence = max(-EVIDENCE_CLAMP, min(EVIDENCE_CLAMP, st.prod_evidence + d))
        if event == "gloss_tap":
            st.gloss_taps += 1
        if event in ("seen_passed", "seen_failed", "gloss_tap"):
            st.exposures += 1
        if event == "mark_known":
            st.status = "known"
        elif event == "mark_unknown" and st.status == "known":
            st.status = "auto"
        self.items[key] = st
        self.conn.execute(
            "INSERT INTO learner_item(item_key, rec_evidence, prod_evidence, exposures, gloss_taps, status,"
            " source, first_seen, last_seen, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(item_key) DO UPDATE SET rec_evidence=excluded.rec_evidence,"
            " prod_evidence=excluded.prod_evidence, exposures=excluded.exposures,"
            " gloss_taps=excluded.gloss_taps, status=excluded.status, last_seen=excluded.last_seen,"
            " updated_at=excluded.updated_at",
            (key, st.rec_evidence, st.prod_evidence, st.exposures, st.gloss_taps, st.status,
             source or event, now, now, now),
        )
        self.conn.execute(
            "INSERT INTO exposure(item_key, event, delta, channel, content_id, at) VALUES (?,?,?,?,?,?)",
            (key, event, d, channel, content_id, now),
        )
        if commit:
            self.conn.commit()

    def set_status(self, key: str, status: str) -> None:
        st = self.items.get(key) or ItemState(key)
        st.status = status
        self.items[key] = st
        now = iso()
        with self.conn:
            self.conn.execute(
                "INSERT INTO learner_item(item_key, status, source, first_seen, last_seen, updated_at)"
                " VALUES (?,?,?,?,?,?) ON CONFLICT(item_key) DO UPDATE SET status=excluded.status,"
                " updated_at=excluded.updated_at",
                (key, status, "manual", now, now, now),
            )

    # ---- coverage ---------------------------------------------------------------------
    def coverage(self, tokens: Iterable[Token], *, exclude_keys: set[str] | None = None) -> dict:
        """Expected fraction of running (countable) tokens the learner knows."""
        now = utcnow()
        total = 0
        known = 0.0
        unknown: dict[str, dict] = {}
        exclude_keys = exclude_keys or set()
        for t in tokens:
            if not t.countable:
                continue
            total += 1
            p = self.token_p(t, now)
            known += p
            if p < 0.5 and t.key not in exclude_keys:
                u = unknown.setdefault(t.key, {"key": t.key, "surface": t.surface, "lemma": t.lemma,
                                               "p": round(p, 3), "count": 0})
                u["count"] += 1
        cov = known / total if total else 1.0
        return {
            "coverage": cov,
            "tokens": total,
            "unknown": sorted(unknown.values(), key=lambda u: (-u["count"], u["p"])),
        }

    # ---- summaries ---------------------------------------------------------------------
    def vocabulary_size(self, theta: float | None = None) -> float:
        """Expected number of known lemmas (receptive), excluding names and function words."""
        th = self.ability.theta if theta is None else theta
        total = 0.0
        now = utcnow()
        direct = {k for k, s in self.items.items() if s.rec_evidence or s.status != "auto"}
        direct |= {k for (k, d) in self.cards if d == "recognize"}
        for key, rank, is_proper, is_function, is_loan, _n_kanji, _pos0, jlpt in self.lex.iter_ranked():
            if is_proper or is_function:
                continue
            if key in direct and theta is None:
                total += self.p_known(key, now=now)
                continue
            r = min(rank, JLPT_RANK[jlpt]) if jlpt else rank
            b = math.log(r) - (LOANWORD_BONUS if is_loan else 0.0)
            total += sigmoid(self.a * (th - b))
        return total

    def vocabulary_interval(self) -> dict:
        ab = self.ability
        lo = self.vocabulary_size(ab.theta - 1.645 * ab.theta_sd)
        hi = self.vocabulary_size(ab.theta + 1.645 * ab.theta_sd)
        mid = self.vocabulary_size()
        return {"estimate": round(mid), "low": round(min(lo, mid)), "high": round(max(hi, mid)),
                "frontier_rank": round(math.exp(ab.theta)), "source": ab.source}
