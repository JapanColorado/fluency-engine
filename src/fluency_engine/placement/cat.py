"""Adaptive yes/no vocabulary-size test (LexTALE-style, with pseudo-words).

Model
-----
Ability θ is on the ln(frequency rank) scale: σ(a(θ − b)) is the probability of
knowing a word of difficulty b = ln(rank) (+ feature adjustments, see
``KnowledgeModel.difficulty``). Each response is modelled with a guessing
(false-alarm) rate g and a small slip rate s:

    P(yes | real word)   = p(1 − s) + (1 − p) g,      p = σ(a(θ − b))
    P(yes | pseudo-word) = g

After some "yes" answers we ask a four-option meaning check, which separates
real knowledge from overclaiming:

    P(correct | know) = 0.95,   P(correct | don't know) = 0.25

The posterior over (θ, g) is kept on a grid (θ: 135 points from ln 100 to ln 80k;
g: 21 points from 0 to 0.5). The next real item is the difficulty that minimises
the expected posterior variance of θ; ~20% of items are pseudo-words. The test
stops when sd(θ) < 0.22 (about ±22% in frontier rank) after at least 30 items, or
after 60 items. Simulations with synthetic learners (scripts/simulate_cat.py) recover
the true frontier within roughly ±25% across levels, guess rates of 0.05–0.2 and
mis-specified discrimination (true a from 1.0 to 2.5 vs assumed 1.5).
"""

from __future__ import annotations

import math
import random
import uuid
from dataclasses import asdict, dataclass, field

from ..lexicon.store import LexemeInfo, Lexicon
from ..model.knowledge import Ability, KnowledgeModel, sigmoid

THETA_GRID = [math.log(100) + i * 0.05 for i in range(135)]
G_GRID = [i * 0.025 for i in range(21)]
SLIP = 0.03
P_MCQ_KNOW, P_MCQ_GUESS = 0.95, 0.25
PSEUDO_RATE = 0.2
MCQ_RATE = 0.3
MIN_ITEMS, MAX_ITEMS, TARGET_SD = 30, 60, 0.22

SELF_LEVELS = {
    "none": 200,
    "beginner": 800,
    "n4": 2000,
    "n3": 4000,
    "n2": 7000,
    "n1": 12000,
    "native_media": 20000,
}


@dataclass
class CATState:
    id: str
    post: list[float]  # flattened [theta][g] posterior, normalised
    history: list[dict] = field(default_factory=list)
    used: list[str] = field(default_factory=list)
    pending: dict | None = None
    seed: int = 0
    done: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> CATState:
        return cls(**d)


def _idx(ti: int, gi: int) -> int:
    return ti * len(G_GRID) + gi


def display_form(lex: Lexicon, info: LexemeInfo) -> str:
    """Pick how a word is shown: usual orthography from JMdict when available."""
    if info.jmdict_ids:
        e = lex.entry(info.jmdict_ids[0])
        if e:
            senses = e["senses"]
            usually_kana = bool(senses) and any(
                "usually written using kana" in m for m in senses[0].get("misc", [])
            )
            if usually_kana or not e["kanji"]:
                return info.reading if info.reading else e["readings"][0]
            if info.lemma in e["kanji"]:
                return info.lemma
            return e["kanji"][0]
    return info.lemma


class PlacementTest:
    def __init__(self, lexicon: Lexicon, model: KnowledgeModel) -> None:
        self.lex = lexicon
        self.model = model
        self.a = model.a
        self._pseudos = sorted(lexicon.pseudowords(), key=lambda x: x[1])

    # ---- lifecycle -----------------------------------------------------------------------
    def start(self, self_level: str = "n3", seed: int | None = None) -> CATState:
        mu = math.log(SELF_LEVELS.get(self_level, 4000))
        sd = 1.0
        # Beta(1.5, 12)-like prior on the guess rate (mean ≈ 0.11)
        post = []
        for th in THETA_GRID:
            pt = math.exp(-0.5 * ((th - mu) / sd) ** 2)
            for g in G_GRID:
                pg = (max(g, 0.005) ** 0.5) * ((1 - g) ** 11)
                post.append(pt * pg)
        z = sum(post)
        state = CATState(id=uuid.uuid4().hex[:12], post=[p / z for p in post],
                         seed=seed if seed is not None else random.randrange(1 << 30))
        state.pending = self._next_item(state)
        return state

    def answer(self, state: CATState, response: str | int | bool) -> CATState:
        """Record an answer to ``state.pending``.

        For a word/pseudo item, response is "yes"/"no". For a meaning check, it is
        the chosen option index.
        """
        item = state.pending
        if item is None:
            return state
        if item["type"] == "yesno":
            said_yes = response in (True, "yes", "y", 1, "1")
            entry = {**item, "yes": said_yes}
            state.history.append(entry)
            rng = random.Random(state.seed + len(state.history))
            if said_yes and item["kind"] == "word" and rng.random() < MCQ_RATE:
                mcq = self._mcq(item, rng)
                if mcq:
                    state.pending = mcq
                    return state
            self._update(state, entry)
        elif item["type"] == "mcq":
            correct = int(response) == item["answer"]
            entry = state.history[-1]
            entry["mcq_correct"] = correct
            self._update(state, entry)
        if self._should_stop(state):
            state.done = True
            state.pending = None
        else:
            state.pending = self._next_item(state)
        return state

    # ---- posterior -----------------------------------------------------------------------
    def _lik(self, entry: dict, th: float, g: float) -> float:
        if entry["kind"] == "pseudo":
            return g if entry["yes"] else 1 - g
        p = sigmoid(self.a * (th - entry["b"]))
        if not entry["yes"]:
            return p * SLIP + (1 - p) * (1 - g)
        k, ng = p * (1 - SLIP), (1 - p) * g
        if "mcq_correct" in entry:
            if entry["mcq_correct"]:
                return k * P_MCQ_KNOW + ng * P_MCQ_GUESS
            return k * (1 - P_MCQ_KNOW) + ng * (1 - P_MCQ_GUESS)
        return k + ng

    def _update(self, state: CATState, entry: dict) -> None:
        post = state.post
        for ti, th in enumerate(THETA_GRID):
            for gi, g in enumerate(G_GRID):
                i = _idx(ti, gi)
                post[i] *= self._lik(entry, th, g)
        z = sum(post) or 1.0
        state.post = [p / z for p in post]

    @staticmethod
    def theta_moments(post: list[float]) -> tuple[float, float]:
        ng = len(G_GRID)
        m = s2 = 0.0
        for ti, th in enumerate(THETA_GRID):
            w = sum(post[ti * ng : (ti + 1) * ng])
            m += w * th
            s2 += w * th * th
        return m, math.sqrt(max(s2 - m * m, 0.0))

    @staticmethod
    def g_mean(post: list[float]) -> float:
        ng = len(G_GRID)
        return sum(post[ti * ng + gi] * g for ti in range(len(THETA_GRID)) for gi, g in enumerate(G_GRID))

    def _should_stop(self, state: CATState) -> bool:
        n = len(state.history)
        if n >= MAX_ITEMS:
            return True
        if n < MIN_ITEMS:
            return False
        return self.theta_moments(state.post)[1] < TARGET_SD

    # ---- item selection -------------------------------------------------------------------
    def _best_difficulty(self, post: list[float]) -> float:
        mu, sd = self.theta_moments(post)
        ng = len(G_GRID)
        marg_t = [sum(post[ti * ng : (ti + 1) * ng]) for ti in range(len(THETA_GRID))]
        g_bar = self.g_mean(post)
        best_b, best_v = mu, float("inf")
        for k in range(-12, 13):
            b = mu + k * max(sd, 0.2) * 0.2
            py_t = []
            for th in THETA_GRID:
                p = sigmoid(self.a * (th - b))
                py_t.append(p * (1 - SLIP) + (1 - p) * g_bar)
            p_yes = sum(w * q for w, q in zip(marg_t, py_t, strict=True))
            ev = 0.0
            for resp_p, liks in ((p_yes, py_t), (1 - p_yes, [1 - q for q in py_t])):
                if resp_p <= 1e-9:
                    continue
                w = [m * lk for m, lk in zip(marg_t, liks, strict=True)]
                z = sum(w)
                mean = sum(wi * th for wi, th in zip(w, THETA_GRID, strict=True)) / z
                var = sum(wi * (th - mean) ** 2 for wi, th in zip(w, THETA_GRID, strict=True)) / z
                ev += resp_p * var
            if ev < best_v:
                best_b, best_v = b, ev
        return best_b

    def _next_item(self, state: CATState) -> dict:
        rng = random.Random(state.seed * 7919 + len(state.history))
        n = len(state.history)
        n_pseudo = sum(1 for h in state.history if h["kind"] == "pseudo")
        mu, _sd = self.theta_moments(state.post)
        if n >= 3 and rng.random() < PSEUDO_RATE and n_pseudo < 0.25 * (n + 1) and self._pseudos:
            target = math.exp(mu)
            cands = [p for p in self._pseudos if p[0] not in state.used]
            cands.sort(key=lambda p: abs(math.log(p[1]) - math.log(target)))
            form, level = rng.choice(cands[:15])
            state.used.append(form)
            return {"type": "yesno", "kind": "pseudo", "id": form, "display": form, "b": math.log(level)}
        b = self._best_difficulty(state.post)
        for width in (0.1, 0.25, 0.5):
            cands = self.lex.testable_near_rank(math.exp(b), rng, width=width, n=5, exclude=set(state.used))
            if cands:
                break
        else:
            cands = self.lex.testable_near_rank(math.exp(b), rng, width=1.5, n=1, exclude=set(state.used))
        info = cands[0]
        state.used.append(info.key)
        return {
            "type": "yesno",
            "kind": "word",
            "id": info.key,
            "display": display_form(self.lex, info),
            "b": self.model.difficulty(info),
            "rank": info.rank,
        }

    def _mcq(self, item: dict, rng: random.Random) -> dict | None:
        info = self.lex.get(item["id"])
        if not info.gloss_en:
            return None
        correct = info.gloss_en.split(";")[0].strip()
        distractors: list[str] = []
        seen = {correct}
        for d in self.lex.testable_near_rank(float(info.rank or 5000), rng, width=0.4, n=40):
            if d.key == info.key or d.pos0 != info.pos0 or not d.gloss_en:
                continue
            g = d.gloss_en.split(";")[0].strip()
            if g in seen:
                continue
            seen.add(g)
            distractors.append(g)
            if len(distractors) == 3:
                break
        if len(distractors) < 3:
            return None
        options = distractors + [correct]
        rng.shuffle(options)
        return {"type": "mcq", "id": item["id"], "display": item["display"],
                "options": options, "answer": options.index(correct)}

    # ---- results -----------------------------------------------------------------------------
    def result(self, state: CATState) -> dict:
        mu, sd = self.theta_moments(state.post)
        g = self.g_mean(state.post)
        return {
            "theta": mu,
            "theta_sd": sd,
            "guess_rate": g,
            "frontier_rank": round(math.exp(mu)),
            "items": len(state.history),
            "pseudo_false_alarms": sum(1 for h in state.history if h["kind"] == "pseudo" and h["yes"]),
            "pseudo_items": sum(1 for h in state.history if h["kind"] == "pseudo"),
        }

    def commit(self, state: CATState) -> dict:
        """Write ability + item evidence into the knowledge model."""
        res = self.result(state)
        g = min(max(res["guess_rate"], 0.02), 0.5)
        self.model.set_ability(Ability(theta=res["theta"], theta_sd=res["theta_sd"],
                                       guess_rate=g, source="placement"))
        for h in state.history:
            if h["kind"] != "word":
                continue
            if h["yes"]:
                if h.get("mcq_correct") is False:
                    delta = math.log((1 - SLIP) * (1 - P_MCQ_KNOW) / (g * (1 - P_MCQ_GUESS)))
                elif h.get("mcq_correct") is True:
                    delta = math.log((1 - SLIP) * P_MCQ_KNOW / (g * P_MCQ_GUESS))
                else:
                    delta = math.log((1 - SLIP) / g)
                event = "cat_yes"
            else:
                delta = math.log(SLIP / (1 - g))
                event = "cat_no"
            self.model.apply_evidence(h["id"], event, delta=delta, source="placement", commit=False)
        self.model.conn.commit()
        res["vocabulary"] = self.model.vocabulary_interval()
        return res
