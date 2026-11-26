"""Fresh contexts for Echo reviews: the same item, never the same card twice.

For cards due in the next few days, the generator writes new short sentences
(receptive: understand the word in a sentence; productive: recall the word from a
cue with the word blanked out). Each sentence is checked deterministically (target
present, everything else within the learner's comfortable vocabulary) and then by an
independent editor pass; only verified contexts are served. If none is available,
the review falls back to a real example (e.g. your Anki sentence) or a previously
used context.
"""

from __future__ import annotations

import json
from datetime import timedelta

from ..db import iso, utcnow
from ..nlp.tokenizer import Token
from ..stream.targets import safe_rank

CONTEXT_SYSTEM = """\
You write short Japanese example sentences for spaced-repetition reviews for one adult learner \
(native language English). Each review must show the word in a *new* situation, so vary topic, \
speaker and grammatical form across sentences.

Rules:
- Natural, idiomatic Japanese a native editor would accept. No romaji or furigana.
- 12–45 characters per sentence, one sentence, self-contained.
- Use the target word once, in the sense given. Any inflected form is fine.
- Every other word must be very common (within the frequency rank the prompt gives).
- The sentence should make the meaning inferable but not trivially (no definitions).
- target_surface is the exact substring of the sentence where the target word appears \
(including its inflection), so it can be blanked out.
- cue_en is a short English hint for the blank (the meaning in this context), for recall cards.
- translation_en is a faithful English translation."""

CONTEXT_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "contexts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "sentence": {"type": "string"},
                                "target_surface": {"type": "string"},
                                "cue_en": {"type": "string"},
                                "translation_en": {"type": "string"},
                            },
                            "required": ["sentence", "target_surface", "cue_en", "translation_en"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["id", "contexts"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

CHECK_SYSTEM = """\
You are a meticulous native Japanese editor checking short example sentences for a learner's \
review cards. A sentence passes only if it is natural Japanese, uses the target word correctly in \
the stated sense, and its English translation is accurate. Be strict about collocations and \
particles: a learner will memorise whatever you let through."""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "ok": {"type": "boolean"},
                    "problem": {"type": "string"},
                },
                "required": ["index", "ok", "problem"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


def _needs_context(app, days: int, limit: int) -> list[dict]:
    horizon = iso(utcnow() + timedelta(days=days))
    out = []
    for r in app.conn.execute(
        "SELECT c.id, c.item_key, c.direction FROM card c WHERE c.suspended = 0 AND c.due <= ? "
        "AND NOT EXISTS (SELECT 1 FROM echo_context e WHERE e.item_key = c.item_key AND e.mode = c.direction "
        "AND e.used_count = 0 AND e.verified = 1) ORDER BY c.due LIMIT ?", (horizon, limit)):
        out.append(dict(r))
    return out


def _item_line(app, i: int, card: dict) -> str:
    info = app.lexicon.get(card["item_key"])
    ex = app.conn.execute("SELECT sentence FROM example WHERE item_key = ? LIMIT 1", (card["item_key"],)).fetchone()
    sense = info.gloss_en or ""
    # Prefer the sense the learner met in an episode, if any.
    for (tj,) in app.conn.execute("SELECT targets_json FROM content WHERE targets_json LIKE ? ORDER BY id DESC LIMIT 1",
                                  (f"%{card['item_key']}%",)):
        for t in json.loads(tj):
            if t["key"] == card["item_key"] and t.get("definition_en"):
                sense = t["definition_en"]
    extra = f"; the learner met it in: 「{ex[0]}」" if ex else ""
    reading = f"（{info.reading}）" if info.reading != info.lemma else ""
    return f"{i}. {info.lemma}{reading} [{info.pos0}] sense: {sense.split(';')[0]}{extra}"


def _validate(app, sentence: str, surface: str, key: str, min_avg: float = 0.92,
              min_word: float = 0.4) -> tuple[bool, str, list[Token]]:
    """Short sentences are judged by their hardest word, not just average coverage."""
    if not (8 <= len(sentence) <= 60):
        return False, "length", []
    if surface not in sentence:
        return False, "target_surface not in sentence", []
    toks = app.tokenizer.tokenize(sentence)
    info = app.lexicon.get(key)
    if not any(t.key == key or t.lemma == info.lemma for t in toks):
        return False, "target lemma not found by tokenizer", toks
    others = [t for t in toks if t.countable and t.key != key and t.lemma != info.lemma]
    if others:
        ps = [app.model.token_p(t) for t in others]
        cov = sum(ps) / len(ps)
        hard = [t.lemma for t, p in zip(others, ps, strict=True) if p < min_word]
        if hard or cov < min_avg:
            return False, f"coverage {cov:.2f} (hard: {','.join(hard)})", toks
    return True, "", toks


def generate_contexts(app, *, days: int = 3, limit: int = 60, per_item: int = 3, batch: int = 15,
                      progress=print) -> dict:
    cards = _needs_context(app, days, limit)
    if not cards:
        return {"cards": 0, "stored": 0}
    sr = safe_rank(app, 0.9)
    stored = rejected = 0
    reasons: list[str] = []
    llm = app.llm
    for start in range(0, len(cards), batch):
        chunk = cards[start:start + batch]
        lines = "\n".join(_item_line(app, i, c) for i, c in enumerate(chunk))
        prompt = (f"The learner reliably knows the ~{sr:,} most frequent words.\n"
                  f"Write {per_item} different sentences for each item:\n{lines}")
        res = llm.complete_json(system=CONTEXT_SYSTEM, prompt=prompt, schema=CONTEXT_SCHEMA,
                                model=app.cfg.llm.generate_model, effort=app.cfg.llm.effort)
        candidates = []
        for item in res.data.get("items", []):
            if not (0 <= item["id"] < len(chunk)):
                continue
            card = chunk[item["id"]]
            for ctx in item["contexts"]:
                ok, why, toks = _validate(app, ctx["sentence"], ctx["target_surface"], card["item_key"])
                if ok:
                    candidates.append((card, ctx, toks))
                else:
                    rejected += 1
                    reasons.append(f"{ctx['sentence']} :: {why}")
        if not candidates:
            continue
        listing = "\n".join(
            f"{i}. target={app.lexicon.get(c['item_key']).lemma} sentence={ctx['sentence']} "
            f"translation={ctx['translation_en']}" for i, (c, ctx, _t) in enumerate(candidates))
        check = llm.complete_json(system=CHECK_SYSTEM, prompt=listing, schema=CHECK_SCHEMA,
                                  model=app.cfg.llm.critique_model, effort=app.cfg.llm.effort)
        verdict = {r["index"]: r for r in check.data.get("results", [])}
        for i, (card, ctx, toks) in enumerate(candidates):
            v = verdict.get(i)
            if not v or not v["ok"]:
                rejected += 1
                reasons.append(f"{ctx['sentence']} :: editor: {v['problem'] if v else 'missing verdict'}")
                continue
            app.conn.execute(
                "INSERT INTO echo_context(item_key, mode, sentence, cue, answer, translation, tokens_json,"
                " coverage, verified, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (card["item_key"], card["direction"], ctx["sentence"], ctx["cue_en"], ctx["target_surface"],
                 ctx["translation_en"], json.dumps([t.to_dict() | {"ruby": t.ruby()} for t in toks],
                                                   ensure_ascii=False), None, 1, iso()),
            )
            stored += 1
        app.conn.commit()
        progress(f"[echo] batch {start // batch + 1}: stored {stored}, rejected {rejected}")
    return {"cards": len(cards), "stored": stored, "rejected": rejected, "rejections": reasons}


def context_for(app, card: dict) -> dict | None:
    """Pick the context to show for a card: unused verified > real example > least-recently used."""
    row = app.conn.execute(
        "SELECT * FROM echo_context WHERE item_key = ? AND mode = ? AND verified = 1 "
        "ORDER BY used_count, RANDOM() LIMIT 1", (card["item_key"], card["direction"])).fetchone()
    if row and row["used_count"] == 0:
        return dict(row) | {"source": "generated"}
    ex = app.conn.execute("SELECT * FROM example WHERE item_key = ? ORDER BY RANDOM() LIMIT 1",
                          (card["item_key"],)).fetchone()
    if ex:
        info = app.lexicon.get(card["item_key"])
        toks = app.tokenizer.tokenize(ex["sentence"])
        surface = next((t.surface for t in toks if t.key == card["item_key"] or t.lemma == info.lemma), info.lemma)
        return {"id": None, "sentence": ex["sentence"], "answer": surface, "cue": info.gloss_en,
                "translation": ex["translation"], "tokens_json": json.dumps(
                    [t.to_dict() | {"ruby": t.ruby()} for t in toks], ensure_ascii=False), "source": ex["source"]}
    if row:
        return dict(row) | {"source": "generated-reused"}
    return None
