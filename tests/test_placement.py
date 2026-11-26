import math
import random

import pytest

from fluency_engine.db import open_learner
from fluency_engine.lexicon.store import Lexicon
from fluency_engine.model.knowledge import KnowledgeModel, sigmoid
from fluency_engine.placement.cat import CATState, PlacementTest


def simulate(lex, tmp_path, true_rank, guess, a_true=1.5, seed=0, level="n3"):
    conn = open_learner(tmp_path / f"l{seed}-{true_rank}.sqlite")
    model = KnowledgeModel(conn, lex, discrimination=1.5)
    test = PlacementTest(lex, model)
    rng = random.Random(seed)
    th = math.log(true_rank)
    st = test.start(level, seed=seed)
    knows = False
    while st.pending:
        it = st.pending
        if it["type"] == "yesno":
            if it["kind"] == "pseudo":
                yes = rng.random() < guess
            else:
                knows = rng.random() < sigmoid(a_true * (th - it["b"]))
                yes = (knows and rng.random() > 0.03) or (not knows and rng.random() < guess)
            st = test.answer(st, "yes" if yes else "no")
        else:
            right = (knows and rng.random() < 0.95) or (not knows and rng.random() < 0.25)
            st = test.answer(st, it["answer"] if right else (it["answer"] + 1) % 4)
        # state must survive JSON round-trips (the API persists it between requests)
        st = CATState.from_dict(st.to_dict())
    return test, st


@pytest.mark.parametrize("true_rank,guess", [(2000, 0.05), (8000, 0.05), (8000, 0.2)])
def test_cat_recovers_frontier(synthetic_lexicon_path, tmp_path, true_rank, guess):
    lex = Lexicon(synthetic_lexicon_path)
    errs = []
    for seed in range(3):
        test, st = simulate(lex, tmp_path, true_rank, guess, seed=seed)
        res = test.result(st)
        assert 30 <= res["items"] <= 60
        errs.append(abs(math.log(res["frontier_rank"] / true_rank)))
    # Mean absolute error in ln-rank below 0.35 (~±40%) across seeds.
    assert sum(errs) / len(errs) < 0.35


def test_overclaiming_raises_guess_rate(synthetic_lexicon_path, tmp_path):
    lex = Lexicon(synthetic_lexicon_path)
    honest, st1 = simulate(lex, tmp_path, 5000, 0.02, seed=11)
    liar, st2 = simulate(lex, tmp_path, 5000, 0.4, seed=11)
    assert liar.result(st2)["guess_rate"] > honest.result(st1)["guess_rate"]


def test_commit_writes_ability_and_evidence(synthetic_lexicon_path, tmp_path):
    lex = Lexicon(synthetic_lexicon_path)
    test, st = simulate(lex, tmp_path, 4000, 0.05, seed=3)
    res = test.commit(st)
    assert test.model.ability.source == "placement"
    assert res["vocabulary"]["estimate"] > 0
    n = test.model.conn.execute("SELECT COUNT(*) FROM exposure WHERE event LIKE 'cat_%'").fetchone()[0]
    assert n > 10
