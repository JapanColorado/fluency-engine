import math
import random
import tempfile
import time
from pathlib import Path

from fluency_engine.db import open_learner
from fluency_engine.lexicon.store import Lexicon
from fluency_engine.model.knowledge import KnowledgeModel, sigmoid
from fluency_engine.placement.cat import PlacementTest

lex = Lexicon("var/lexicon.sqlite")
results = []
for true_rank, true_g, a_true, level in [(1500, 0.05, 1.5, "n4"), (7000, 0.05, 1.5, "n3"), (7000, 0.2, 1.5, "n2"), (15000, 0.08, 2.5, "n2"), (4000, 0.1, 1.0, "n1")]:
    for rep in range(3):
        d = tempfile.mkdtemp()
        conn = open_learner(Path(d)/"l.sqlite")
        model = KnowledgeModel(conn, lex, discrimination=1.5)
        test = PlacementTest(lex, model)
        rng = random.Random(rep*100 + true_rank)
        th = math.log(true_rank)
        st = test.start(level, seed=rep)
        t0 = time.time()
        while st.pending:
            it = st.pending
            if it["type"] == "yesno":
                if it["kind"] == "pseudo":
                    yes = rng.random() < true_g
                else:
                    p = sigmoid(a_true*(th - it["b"]))
                    know = rng.random() < p
                    it["_know"] = know
                    yes = (know and rng.random() > 0.03) or (not know and rng.random() < true_g)
                st = test.answer(st, "yes" if yes else "no")
            else:
                know = st.history[-1].get("_know", False)
                ans = it["answer"] if (know and rng.random() < 0.95) or (not know and rng.random() < 0.25) else (it["answer"]+1) % 4
                st = test.answer(st, ans)
        r = test.result(st)
        results.append((true_rank, true_g, a_true, r["frontier_rank"], round(r["theta_sd"],2), round(r["guess_rate"],3), r["items"], round(time.time()-t0,1)))
        print(results[-1], flush=True)
