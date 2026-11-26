import math

from fsrs import Card, Rating

from fluency_engine.db import utcnow
from fluency_engine.lexicon.store import Lexicon
from fluency_engine.model.knowledge import Ability


def test_pos_aware_jmdict_matching(mini_lexicon_path):
    lex = Lexicon(mini_lexicon_path)
    # The particle に must not be glossed as 荷 "load".
    assert lex.get("lex:に|に|助詞").gloss_en.startswith("at")
    assert lex.get("lex:た|た|助動詞").gloss_en.startswith("did")
    # Katakana loanwords match JMdict's katakana readings.
    assert lex.get("lex:ケーキ|けーき|名詞").gloss_en == "cake"
    # Homographs get their own entries.
    assert "direction" in lex.get("lex:方|ほう|名詞").gloss_en
    assert "person" in lex.get("lex:方|かた|名詞").gloss_en


def test_unknown_lexeme_falls_back(mini_lexicon_path):
    lex = Lexicon(mini_lexicon_path)
    info = lex.get("lex:存在しない語|そんざいしないご|名詞")
    assert info.rank is None
    assert lex.effective_rank(info) > lex.max_rank


def test_prior_decreases_with_rank(app):
    m = app.model
    common = m.p_known("lex:食べる|たべる|動詞")
    rare = m.p_known("lex:難解|なんかい|形状詞")
    assert common > 0.95
    assert rare < common


def test_evidence_moves_probability_and_is_logged(app):
    m = app.model
    key = "lex:誘惑|ゆうわく|名詞"
    p0 = m.p_known(key)
    m.apply_evidence(key, "gloss_tap", content_id=1)
    assert m.p_known(key) < p0
    m.apply_evidence(key, "mark_known")
    assert m.p_known(key) >= 0.97
    rows = app.conn.execute("SELECT event FROM exposure WHERE item_key = ?", (key,)).fetchall()
    assert [r[0] for r in rows] == ["gloss_tap", "mark_known"]
    m.reload()
    assert m.items[key].status == "known"


def test_fsrs_card_drives_recognition(app):
    m = app.model
    key = "lex:難解|なんかい|形状詞"
    card = Card()
    now = utcnow()
    card, _ = m.scheduler.review_card(card, Rating.Good, review_datetime=now)
    card, _ = m.scheduler.review_card(card, Rating.Good, review_datetime=now)
    m.cards[(key, "recognize")] = card
    assert m.p_known(key) > 0.9


def test_coverage_counts_running_tokens(app):
    toks = app.tokenizer.tokenize("私は猫が好きです。")
    cov = app.model.coverage(toks)
    assert cov["tokens"] == 6
    assert cov["coverage"] > 0.95
    hard = app.tokenizer.tokenize("難解な抽象的議論。")
    assert app.model.coverage(hard)["coverage"] < cov["coverage"]


def test_vocabulary_interval_orders(app):
    app.model.set_ability(Ability(theta=math.log(3000), theta_sd=0.3, source="test"))
    v = app.model.vocabulary_interval()
    assert v["low"] <= v["estimate"] <= v["high"]


def test_curriculum_prior_and_compound_transparency(app):
    from dataclasses import replace

    m = app.model
    base = app.lexicon.get("lex:存在しない語|そんざいしないご|名詞")  # unseen → very rare
    rare = replace(base, parts=(), jlpt=None)
    assert m.prior(rare) < 0.1
    # A JLPT N5 word is treated as rank ≤ 700 whatever its corpus frequency.
    assert m.prior(replace(rare, jlpt=5)) > 0.95
    # A compound of two well-known parts is likely known even if the compound is rare.
    comp = replace(rare, parts=("lex:経済|けいざい|名詞", "lex:政策|せいさく|名詞"))
    p_parts = m.prior(app.lexicon.get("lex:経済|けいざい|名詞")) * m.prior(app.lexicon.get("lex:政策|せいさく|名詞"))
    assert abs(m.prior(comp) - max(m.prior(rare), 0.9 * p_parts)) < 1e-9
    # Interjections are transparent.
    assert m.prior(replace(rare, pos0="感動詞")) >= 0.9
