"""Edge Stream: generate an episode at the learner's coverage frontier.

Pipeline (each step recorded in the stored episode for auditing):

1. Pick genre/topic (rotating through configured genres and interests).
2. Build a candidate pool of edge-of-knowledge target words + weak recent targets.
3. Generate (structured JSON) with the generator model.
4. Deterministic check: tokenize with Sudachi, compute *expected coverage* against
   the knowledge model (never the LLM's self-report), count target uses, list
   probably-unknown non-target words.
5. Revise up to ``max_revisions`` times, naming the offending words, until the text
   is inside the coverage band with the targets used properly. Keep the best draft.
6. Independent critique by a different model tier (native-editor prompt). If it
   finds real problems, apply the fixes once and re-check coverage.
7. Store tokens, glosses, targets, coverage and verification; synthesize audio.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import dataclass, field

from ..db import iso
from ..nlp.tokenizer import Token
from .prompts import (
    CRITIQUE_SCHEMA,
    CRITIQUE_SYSTEM,
    EPISODE_SCHEMA,
    GENERATE_SYSTEM,
    GENRES,
    REVISE_SYSTEM,
    critique_prompt,
    generate_prompt,
    revise_prompt,
)
from .targets import Candidate, candidate_pool, remeet_items, safe_rank


def describe_level(app) -> str:
    import math

    r = math.exp(app.model.ability.theta)
    band = ("beginner" if r < 1000 else "elementary (≈JLPT N4)" if r < 2500 else
            "intermediate (≈JLPT N3)" if r < 5000 else "upper-intermediate (≈JLPT N2)" if r < 9000 else
            "advanced (≈JLPT N1)" if r < 15000 else "very advanced")
    return f"{band}; knows about half the words around frequency rank {int(r):,}"


def pick_genre(app, rng: random.Random) -> str:
    genres = [g for g in app.cfg.learner.genres if g in GENRES] or list(GENRES)
    recent = [r[0] for r in app.conn.execute(
        "SELECT genre FROM content WHERE kind='episode' ORDER BY id DESC LIMIT ?", (len(genres) * 2,))]
    counts = {g: recent.count(g) for g in genres}
    least = min(counts.values())
    return rng.choice([g for g in genres if counts[g] == least])


def pick_topic(app, genre: str, rng: random.Random) -> str:
    interests = list(app.cfg.learner.interests) or ["everyday life"]
    if genre in ("fiction", "dialogue"):
        interests += ["everyday life in Japan", "work and relationships"]
    recent = [r[0] for r in app.conn.execute(
        "SELECT topic FROM content WHERE kind='episode' ORDER BY id DESC LIMIT 6")]
    choices = [i for i in interests if not any(i in (t or "") for t in recent)] or interests
    area = rng.choice(choices)
    return (f"Choose a specific, concrete topic connected to: {area}. Something an intelligent adult "
            f"would find genuinely interesting, not a textbook cliché.")


@dataclass
class Analysis:
    draft: dict
    line_tokens: list[list[Token]]
    coverage: float
    coverage_non_target: float
    tokens: int
    targets: list[dict]
    problems: list[dict]
    target_problems: list[str]
    acceptable: bool
    ideal: bool
    notes: list[str] = field(default_factory=list)
    contributors: list[dict] = field(default_factory=list)

    def revision_words(self, limit: int = 12) -> list[dict]:
        """Probably-unknown words first, then the biggest contributors to the coverage gap."""
        out = list(self.problems[:limit])
        keys = {w["key"] for w in out}
        for c in self.contributors:
            if len(out) >= limit:
                break
            if c["key"] not in keys:
                out.append(c)
                keys.add(c["key"])
        return out

    @property
    def good_targets(self) -> int:
        return sum(1 for t in self.targets if t["count"] >= (1 if t["remeet"] else 2))

    def score(self) -> float:
        return self.coverage + 0.01 * self.good_targets - 0.004 * len(self.problems)

    def summary(self) -> dict:
        return {"coverage": round(self.coverage, 4), "coverage_non_target": round(self.coverage_non_target, 4),
                "tokens": self.tokens, "good_targets": self.good_targets,
                "problems": [p["lemma"] for p in self.problems], "target_problems": self.target_problems}


def _resolve_target(app, word: str, by_lemma: dict[str, Candidate]) -> tuple[str, Candidate | None]:
    w = word.strip()
    if w in by_lemma:
        c = by_lemma[w]
        return c.key, c
    for c in by_lemma.values():
        if w in (c.reading, c.lemma.rstrip("る")):
            return c.key, c
    for k in app.tokenizer.dictionary_keys(w):
        for c in by_lemma.values():
            if c.key == k:
                return k, c
    key = app.tokenizer.lemma_key(w) or f"lex:{w}|{w}|名詞"
    for c in by_lemma.values():
        if c.key == key:
            return key, c
    return key, None


def analyze(app, draft: dict, pool: list[Candidate], remeet: list[Candidate], n_targets: int) -> Analysis:
    cfgl = app.cfg.learner
    by_lemma = {c.lemma: c for c in pool + remeet}
    line_tokens = [app.tokenizer.tokenize(ln.get("text", "")) for ln in draft.get("lines", [])]
    all_tokens = [t for lt in line_tokens for t in lt]
    targets: list[dict] = []
    seen_keys: set[str] = set()
    for t in draft.get("targets_used", []):
        key, cand = _resolve_target(app, t.get("word", ""), by_lemma)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        info = app.lexicon.get(key)
        count = sum(1 for tok in all_tokens if tok.key == key)
        if count == 0:
            # The text may realise the lemma under a different reading/POS key; adopt the key
            # the learner actually sees so glosses, cards and evidence line up.
            seen = Counter(tok.key for tok in all_tokens if tok.lemma == info.lemma and tok.countable)
            if seen:
                key, count = seen.most_common(1)[0]
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                info = app.lexicon.get(key)
        targets.append({
            "key": key, "lemma": info.lemma, "reading": info.reading, "count": count,
            "definition_ja": t.get("definition_ja", ""), "definition_en": t.get("definition_en", ""),
            "gloss_en": info.gloss_en, "rank": info.rank, "remeet": bool(cand and cand.remeet),
            "from_pool": cand is not None, "p_before": round(app.model.p_known(key), 3),
        })
    target_keys = {t["key"] for t in targets}
    cov = app.model.coverage(all_tokens, exclude_keys=target_keys)
    non_target = [t for t in all_tokens if t.countable and t.key not in target_keys]
    cov_nt = (sum(app.model.token_p(t) for t in non_target) / len(non_target)) if non_target else 1.0
    problems = [u for u in cov["unknown"] if not app.lexicon.get(u["key"]).is_proper]
    # Words that cost the most expected coverage: (1 − p) × count, including "probably known"
    # words. When coverage is short, the deficit is usually spread over many such words.
    mass: dict[str, dict] = {}
    for t in non_target:
        if t.is_proper or t.is_oov:
            continue
        p = app.model.token_p(t)
        if p >= 0.8:
            continue
        m = mass.setdefault(t.key, {"key": t.key, "surface": t.surface, "lemma": t.lemma, "p": round(p, 3),
                                    "count": 0, "mass": 0.0})
        m["count"] += 1
        m["mass"] += 1 - p
    contributors = sorted(mass.values(), key=lambda m: -m["mass"])
    tprobs: list[str] = []
    new_targets = [t for t in targets if not t["remeet"]]
    good_new = [t for t in new_targets if t["count"] >= 2]
    if len(good_new) < max(3, n_targets - 2):
        tprobs.append(f"Only {len(good_new)} target words are used at least twice; use at least "
                      f"{max(3, n_targets - 2)} targets from the candidate list, each twice or more.")
    for t in new_targets:
        if t["count"] == 0:
            tprobs.append(f"{t['lemma']} is listed in targets_used but never appears; use it at least twice "
                          f"or remove it from targets_used.")
        elif t["count"] == 1:
            tprobs.append(f"{t['lemma']} appears only once; use it at least once more in a different sentence.")
        if not t["from_pool"] and t["p_before"] > 0.6:
            tprobs.append(f"{t['lemma']} is not a candidate target (the learner probably knows it); "
                          f"remove it from targets_used.")
    acceptable = cov["coverage"] >= cfgl.coverage_min and len(problems) <= 4 and not any(
        "Only" in p for p in tprobs)
    ideal = acceptable and cov["coverage"] >= cfgl.coverage_target and len(problems) <= 2 and not tprobs
    return Analysis(draft, line_tokens, cov["coverage"], cov_nt, cov["tokens"], targets, problems, tprobs,
                    acceptable, ideal, contributors=contributors)


def _token_payload(app, tok: Token, target_keys: set[str]) -> dict:
    d = tok.to_dict()
    d["p"] = round(app.model.token_p(tok), 3)
    d["t"] = tok.key in target_keys
    d["ruby"] = [[s, r] for s, r in tok.ruby()]
    return d


def store_episode(app, a: Analysis, *, genre: str, verification: dict, attempts: list[dict],
                  llm_calls: list[dict], sr: int) -> int:
    target_keys = {t["key"] for t in a.targets}
    defs = {t["key"]: t for t in a.targets}
    glosses: dict[str, dict] = {}
    lines = []
    for ln, toks in zip(a.draft["lines"], a.line_tokens, strict=True):
        payload = []
        for tok in toks:
            payload.append(_token_payload(app, tok, target_keys))
            if tok.countable and tok.key not in glosses:
                info = app.lexicon.get(tok.key)
                g = {"lemma": info.lemma, "reading": info.reading, "pos": info.pos0, "rank": info.rank,
                     "en": info.gloss_en, "entries": list(info.jmdict_ids)}
                if tok.key in defs:
                    g["ja"] = defs[tok.key]["definition_ja"]
                    g["en_context"] = defs[tok.key]["definition_en"]
                glosses[tok.key] = g
        lines.append({"speaker": ln.get("speaker", ""), "text": ln["text"],
                      "translation_en": ln.get("translation_en", ""), "tokens": payload})
    body = {"lines": lines, "speakers": a.draft.get("speakers", []), "questions": a.draft.get("questions", []),
            "glosses": glosses}
    detail = {**a.summary(), "unknown": a.problems, "safe_rank": sr, "attempts": attempts}
    cur = app.conn.execute(
        "INSERT INTO content(kind, genre, topic, title, body_json, targets_json, coverage, coverage_detail_json,"
        " verification_json, llm_meta_json, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("episode", genre, a.draft.get("topic"), a.draft.get("title"), json.dumps(body, ensure_ascii=False),
         json.dumps(a.targets, ensure_ascii=False), a.coverage, json.dumps(detail, ensure_ascii=False),
         json.dumps(verification, ensure_ascii=False), json.dumps({"calls": llm_calls}, ensure_ascii=False),
         "rejected" if verification.get("rejected") else "ready", iso()),
    )
    app.conn.commit()
    return cur.lastrowid


def generate_episode(app, *, genre: str | None = None, topic: str | None = None, progress=print,
                     audio: bool = True, max_revisions: int = 2, seed: int | None = None) -> dict:
    rng = random.Random(seed)
    cfg = app.cfg
    n_targets = cfg.learner.targets_per_episode
    genre = genre or pick_genre(app, rng)
    if genre not in GENRES:
        raise ValueError(f"unknown genre {genre!r}; choose from {sorted(GENRES)}")
    topic_hint = topic or pick_topic(app, genre, rng)
    pool = candidate_pool(app, n=40, seed=rng.randrange(1 << 30))
    remeet = remeet_items(app, 3)
    sr = safe_rank(app)
    avoid = [r[0] for r in app.conn.execute(
        "SELECT title FROM content WHERE kind='episode' ORDER BY id DESC LIMIT 10") if r[0]]
    calls: list[dict] = []

    def call(system: str, prompt: str, schema: dict, model: str, step: str) -> dict:
        res = app.llm.complete_json(system=system, prompt=prompt, schema=schema, model=model,
                                    effort=cfg.llm.effort)
        calls.append({"step": step, **res.meta()})
        return res.data

    progress(f"[stream] {genre}: generating with {len(pool)} candidates (safe rank {sr:,})")
    prompt = generate_prompt(genre=genre, topic_hint=topic_hint, chars=cfg.learner.episode_chars,
                             n_targets=n_targets, safe_rank=sr, candidates=pool, remeet=remeet,
                             avoid_titles=avoid, level_desc=describe_level(app))
    draft = call(GENERATE_SYSTEM, prompt, EPISODE_SCHEMA, cfg.llm.generate_model, "generate")
    analyses = [analyze(app, draft, pool, remeet, n_targets)]
    progress(f"[stream]   draft: {analyses[-1].summary()}")
    while not analyses[-1].ideal and len(analyses) <= max_revisions:
        last = analyses[-1]
        words = last.revision_words()
        if not words and not last.target_problems:
            break
        rp = revise_prompt(last.draft, problem_words=words, target_problems=last.target_problems,
                           safe_rank=sr, n_targets=n_targets)
        draft = call(REVISE_SYSTEM, rp, EPISODE_SCHEMA, cfg.llm.generate_model, f"revise{len(analyses)}")
        analyses.append(analyze(app, draft, pool, remeet, n_targets))
        progress(f"[stream]   revision {len(analyses) - 1}: {analyses[-1].summary()}")
    best = max(analyses, key=lambda a: (a.acceptable, a.score()))
    attempts = [a.summary() for a in analyses]

    progress("[stream]   critique…")
    crit = call(CRITIQUE_SYSTEM, critique_prompt(best.draft, genre), CRITIQUE_SCHEMA, cfg.llm.critique_model,
                "critique")
    verification: dict = {"critique": crit, "fixes_applied": False}
    serious = [i for i in crit.get("issues", []) if i.get("severity", 0) >= 2]
    if crit.get("verdict") != "accept" or any(i.get("severity", 0) >= 3 for i in serious):
        if serious:
            fp = revise_prompt(best.draft, problem_words=[], target_problems=[], editor_fixes=serious, safe_rank=sr)
            fixed = call(REVISE_SYSTEM, fp, EPISODE_SCHEMA, cfg.llm.generate_model, "apply_fixes")
            fa = analyze(app, fixed, pool, remeet, n_targets)
            progress(f"[stream]   after editor fixes: {fa.summary()}")
            attempts.append({**fa.summary(), "after_critique": True})
            if fa.coverage < cfg.learner.coverage_min and fa.revision_words():
                # The editor often restores natural-but-rarer words; find natural alternatives or
                # promote essential ones to targets, keeping the editor's fixes.
                rp = revise_prompt(fa.draft, problem_words=fa.revision_words(), target_problems=fa.target_problems,
                                   safe_rank=sr, n_targets=n_targets, keep_editor_fixes=True)
                fixed2 = call(REVISE_SYSTEM, rp, EPISODE_SCHEMA, cfg.llm.generate_model, "post_fix_revise")
                fb = analyze(app, fixed2, pool, remeet, n_targets)
                progress(f"[stream]   post-fix revision: {fb.summary()}")
                attempts.append({**fb.summary(), "after_critique": True, "post_fix": True})
                if fb.score() > fa.score():
                    fa = fb
            if fa.coverage >= best.coverage - 0.015 and fa.good_targets >= best.good_targets - 1:
                best = fa
                verification["fixes_applied"] = True
            else:
                verification["fixes_rejected_reason"] = "fixes lowered coverage or dropped targets"
        if crit.get("verdict") == "reject" and not verification["fixes_applied"]:
            verification["rejected"] = True
    verification["accepted_coverage"] = best.acceptable
    if not best.acceptable:
        verification["below_band"] = True

    cid = store_episode(app, best, genre=genre, verification=verification, attempts=attempts, llm_calls=calls,
                        sr=sr)
    progress(f"[stream]   stored episode {cid}: 「{best.draft.get('title')}」 coverage {best.coverage:.1%}")
    if audio:
        from ..tts.voicevox import synthesize_episode

        synthesize_episode(app, cid, progress=progress)
    return {"id": cid, "title": best.draft.get("title"), "coverage": round(best.coverage, 4),
            "targets": best.targets, "verification": verification, "attempts": attempts}
