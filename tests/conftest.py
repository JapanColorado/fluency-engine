"""Shared fixtures.

* ``mini_lexicon``: a real lexicon build from a 37-entry JMdict fixture and the top
  30k rows of the bundled frequency list (fast, no downloads).
* ``synthetic_lexicon``: 40k fake lexemes with glosses, for statistical tests of the
  placement test that need dense rank coverage.
* ``app``: a full App on a temporary learner DB with a fake LLM.
"""

from __future__ import annotations

import gzip
import math
import warnings
from pathlib import Path

import pytest

warnings.filterwarnings("ignore", category=DeprecationWarning)

from fluency_engine.config import Config  # noqa: E402
from fluency_engine.lexicon.build import SCHEMA, build_lexicon  # noqa: E402
from fluency_engine.lexicon.sources import resource_path  # noqa: E402
from fluency_engine.model.knowledge import Ability  # noqa: E402
from fluency_engine.services import build_app  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def mini_lexicon_path(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("lex")
    freq = d / "freq.tsv.gz"
    with gzip.open(resource_path("ja_lemma_freq.tsv.gz"), "rt", encoding="utf-8") as src, \
            gzip.open(freq, "wt", encoding="utf-8") as dst:
        for i, line in enumerate(src):
            if i > 30_002:
                break
            dst.write(line)
    out = d / "lexicon.sqlite"
    build_lexicon(out, FIXTURES / "mini_jmdict.xml", freq, resource_path("ja_pseudowords.tsv.gz"),
                  progress=lambda *_: None)
    return out


@pytest.fixture(scope="session")
def synthetic_lexicon_path(tmp_path_factory) -> Path:
    import sqlite3

    d = tmp_path_factory.mktemp("synlex")
    p = d / "lexicon.sqlite"
    conn = sqlite3.connect(p)
    conn.executescript(SCHEMA)
    rows = []
    for r in range(1, 40001):
        key = f"lex:語{r}|ご{r}|名詞"
        rows.append((key, f"語{r}", f"ご{r}", "名詞", "名詞-普通名詞-一般", 1e6 / r, math.log10(1e6 / r) + 3, r,
                     "{}", 0, 0, 0, 2, None, f"meaning {r}", None))
    conn.executemany("INSERT INTO lexeme VALUES (" + ",".join("?" * 16) + ")", rows)
    conn.executemany("INSERT INTO pseudoword VALUES (?, ?)",
                     [(f"偽{i}", int(500 * 1.01 ** i)) for i in range(400)])
    conn.execute("INSERT INTO meta VALUES ('built_at', 'test')")
    conn.commit()
    conn.close()
    return p


def make_cfg(tmp_path: Path, lexicon_path: Path) -> Config:
    cfg = Config(data_dir=tmp_path)
    cfg.ensure_dirs()
    target = cfg.lexicon_path
    if not target.exists():
        target.symlink_to(lexicon_path)
    cfg.tts.provider = "none"
    return cfg


@pytest.fixture
def cfg(tmp_path, mini_lexicon_path) -> Config:
    return make_cfg(tmp_path, mini_lexicon_path)


@pytest.fixture
def app(cfg):
    from fluency_engine.llm.provider import FakeProvider

    a = build_app(cfg, llm=FakeProvider(lambda s, p, schema: {}))
    a.model.set_ability(Ability(theta=math.log(5000), theta_sd=0.3, source="test"))
    return a
