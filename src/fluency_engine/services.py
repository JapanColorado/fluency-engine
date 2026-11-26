"""Wires configuration, databases, tokenizer, knowledge model and providers together."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from functools import cached_property

from .config import Config, load_config
from .db import open_learner
from .lexicon.store import Lexicon
from .model.knowledge import KnowledgeModel
from .nlp.tokenizer import Tokenizer, get_tokenizer


@dataclass
class App:
    cfg: Config
    conn: sqlite3.Connection
    lexicon: Lexicon
    tokenizer: Tokenizer
    model: KnowledgeModel
    _llm: object | None = field(default=None, repr=False)

    @property
    def llm(self):
        if self._llm is None:
            from .llm.provider import make_provider

            self._llm = make_provider(self.cfg)
        return self._llm

    @llm.setter
    def llm(self, provider) -> None:
        self._llm = provider

    @cached_property
    def tts(self):
        from .tts.voicevox import make_tts

        return make_tts(self.cfg)


def build_app(cfg: Config | None = None, *, llm=None) -> App:
    cfg = cfg or load_config()
    cfg.ensure_dirs()
    conn = open_learner(cfg.learner_path)
    lexicon = Lexicon(cfg.lexicon_path)
    model = KnowledgeModel(conn, lexicon, discrimination=cfg.learner.prior_discrimination,
                           desired_retention=cfg.learner.desired_retention)
    return App(cfg=cfg, conn=conn, lexicon=lexicon, tokenizer=get_tokenizer(), model=model, _llm=llm)
