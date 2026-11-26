"""Generic Anki importer: .apkg/.colpkg/.anki2 → knowledge items + FSRS cards.

Handles all three collection formats found in exports:

* ``collection.anki21b`` – zstd-compressed SQLite, schema 18 (Anki ≥ 2.1.50 exports)
* ``collection.anki21``  – SQLite schema 11
* ``collection.anki2``   – legacy SQLite (in new exports this is a stub; we skip it)

Field detection is heuristic but tuned for the two deck families you use:

* premade vocab decks (Core 2k/6k, Kaishi 1.5k, Tango): a short word field plus
  optional reading/meaning/sentence fields;
* mined sentence cards (Lapis, Senren, Animecards, Migaku, JPMN): a target-word
  field (``Expression``/``Word``/``Target Word``) and a ``Sentence`` field.

Each note type gets a mapping chosen from field names *and* content statistics
(Japanese-character ratio, length, sentence punctuation). Run with ``--dry-run``
to see the mapping and samples; override with ``--map``.

Review history: if the card carries an FSRS memory state (Anki ≥ 23.10 with FSRS
on), it is used directly; otherwise the revlog is replayed through py-fsrs.
By default cards are imported as *evidence only* (suspended in Echo) so you can
keep reviewing in Anki without double reviews; ``--migrate`` makes them active
Echo cards.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fsrs import Card, Rating, Scheduler, State

from ..db import iso
from ..model.knowledge import EVIDENCE, KnowledgeModel
from ..nlp.kana import has_japanese, kata_to_hira
from ..nlp.tokenizer import CONTENT_POS0, Tokenizer

# ---- opening collections --------------------------------------------------------------


def open_collection(path: Path) -> tuple[sqlite3.Connection, tempfile.TemporaryDirectory | None]:
    path = Path(path)
    if path.suffix in (".anki2", ".anki21"):
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True), None
    tmp = tempfile.TemporaryDirectory(prefix="fe-anki-")
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "collection.anki21b" in names:
            import zstandard

            raw = zf.read("collection.anki21b")
            data = zstandard.ZstdDecompressor().stream_reader(raw).read()
            out = Path(tmp.name) / "collection.sqlite"
            out.write_bytes(data)
        elif "collection.anki21" in names:
            out = Path(tmp.name) / "collection.sqlite"
            out.write_bytes(zf.read("collection.anki21"))
        elif "collection.anki2" in names:
            out = Path(tmp.name) / "collection.sqlite"
            out.write_bytes(zf.read("collection.anki2"))
        else:
            raise ValueError(f"{path}: no Anki collection inside (found {sorted(names)[:5]})")
    conn = sqlite3.connect(out)
    conn.row_factory = sqlite3.Row
    return conn, tmp


@dataclass
class NoteType:
    id: int
    name: str
    fields: list[str]
    templates: dict[int, str]
    is_cloze: bool = False


def read_notetypes(conn: sqlite3.Connection) -> dict[int, NoteType]:
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notetypes'"
    ).fetchone()
    out: dict[int, NoteType] = {}
    if has_table:
        for r in conn.execute("SELECT id, name FROM notetypes"):
            out[r[0]] = NoteType(r[0], r[1], [], {})
        for r in conn.execute("SELECT ntid, ord, name FROM fields ORDER BY ntid, ord"):
            if r[0] in out:
                out[r[0]].fields.append(r[2])
        for r in conn.execute("SELECT ntid, ord, name FROM templates"):
            if r[0] in out:
                out[r[0]].templates[r[1]] = r[2]
    else:
        models = json.loads(conn.execute("SELECT models FROM col").fetchone()[0])
        for mid, m in models.items():
            out[int(mid)] = NoteType(
                int(mid),
                m["name"],
                [f["name"] for f in sorted(m["flds"], key=lambda f: f["ord"])],
                {t["ord"]: t["name"] for t in m["tmpls"]},
                is_cloze=m.get("type") == 1,
            )
    return out


# ---- text cleaning --------------------------------------------------------------------------

_SOUND_RE = re.compile(r"\[sound:[^\]]*\]")
_TAG_RE = re.compile(r"<[^>]+>")
_RUBY_RE = re.compile(r"<rt>.*?</rt>|<rp>.*?</rp>", re.S)
_FURI_RE = re.compile(r" ?([^ \[\]>]+?)\[[^\]]*\]")
_CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)(?:::[^}]*)?\}\}")
_BOLD_RE = re.compile(r"<(b|strong|u|em)>(.*?)</\1>", re.S | re.I)


def clean_field(raw: str) -> str:
    s = _SOUND_RE.sub("", raw)
    s = _CLOZE_RE.sub(r"\1", s)
    s = _RUBY_RE.sub("", s)
    s = re.sub(r"<br\s*/?>|</div>|</p>", " ", s, flags=re.I)
    s = _TAG_RE.sub("", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = _FURI_RE.sub(r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def reading_from_field(raw: str) -> str:
    """Kana reading from a reading field; handles Anki furigana syntax 漢字[かんじ]."""
    s = _SOUND_RE.sub("", raw)
    s = _TAG_RE.sub("", html.unescape(s))
    s = re.sub(r" ?[^ \[\]]+?\[([^\]]*)\]", r"\1", s)
    return re.sub(r"\s+", "", s)


def bold_spans(raw: str) -> list[str]:
    return [clean_field(m.group(2)) for m in _BOLD_RE.finditer(raw) if clean_field(m.group(2))]


# ---- field mapping ----------------------------------------------------------------------------

_WORD_NAMES = ["target word", "vocabulary-kanji", "expression", "word", "vocab", "vocabulary",
               "term", "headword", "key", "front", "単語", "語彙", "言葉"]
_READING_NAMES = ["reading", "kana", "読み", "よみ", "furigana"]  # in order of preference
_SENTENCE_NAMES = ["sentence", "example", "例文", "文"]
_NEVER_WORD = ["furigana", "reading", "meaning", "english", "audio", "sentence", "pitch",
               "definition", "glossary", "note", "image", "picture", "translation", "freq",
               "index", "hint", "misc", "pos", "caution", "kana", "sound", "tags"]
_NEVER_SENTENCE = ["translation", "english", "meaning", "audio", "furigana", "reading", "kana",
                   "clozed", "image", "picture"]


@dataclass
class FieldStats:
    name: str
    jp_ratio: float
    avg_len: float
    punct_ratio: float
    bold_ratio: float


@dataclass
class Mapping:
    notetype: str
    word: str | None = None
    reading: str | None = None
    sentence: str | None = None
    word_from_bold: bool = False
    reason: str = ""

    def usable(self) -> bool:
        return bool(self.word or (self.sentence and self.word_from_bold))


def field_stats(conn: sqlite3.Connection, nt: NoteType, sample: int = 200) -> list[FieldStats]:
    rows = conn.execute("SELECT flds FROM notes WHERE mid = ? LIMIT ?", (nt.id, sample)).fetchall()
    acc = defaultdict(lambda: [0, 0, 0, 0, 0])  # n, jp, len, punct, bold
    for (flds,) in rows:
        vals = flds.split("\x1f")
        for i, name in enumerate(nt.fields):
            raw = vals[i] if i < len(vals) else ""
            txt = clean_field(raw)
            a = acc[name]
            if not txt:
                continue
            a[0] += 1
            a[1] += has_japanese(txt)
            a[2] += len(txt)
            a[3] += any(p in txt for p in "。！？!?")
            a[4] += bool(_BOLD_RE.search(raw))
    out = []
    for name in nt.fields:
        n, jp, ln, pu, bo = acc[name]
        out.append(FieldStats(name, jp / n if n else 0, ln / n if n else 0, pu / n if n else 0,
                              bo / n if n else 0))
    return out


def _name_rank(name: str, names: list[str]) -> int | None:
    low = name.lower().strip()
    for i, cand in enumerate(names):
        if low == cand:
            return i
    for i, cand in enumerate(names):
        if cand in low:
            return i + len(names)
    return None


def detect_mapping(conn: sqlite3.Connection, nt: NoteType) -> Mapping:
    stats = field_stats(conn, nt)
    m = Mapping(nt.name)
    jp_fields = [s for s in stats if s.jp_ratio >= 0.6]
    # Word field: name match first, then short Japanese fields without punctuation.
    best = None
    for s in jp_fields:
        low = s.name.lower()
        if any(x in low for x in _NEVER_WORD) and _name_rank(s.name, _WORD_NAMES[:2]) is None:
            continue
        if s.avg_len > 15 or s.punct_ratio > 0.3:
            continue
        r = _name_rank(s.name, _WORD_NAMES)
        score = (100 - r) if r is not None else 0
        score += 10 if s.avg_len <= 8 else 0
        if best is None or score > best[0]:
            best = (score, s.name)
    if best:
        m.word = best[1]
    # Sentence field: long Japanese text, preferably named "sentence".
    best = None
    for s in jp_fields:
        if s.name == m.word:
            continue
        low = s.name.lower()
        if any(x in low for x in _NEVER_SENTENCE):
            continue
        if s.avg_len < 8:
            continue
        r = _name_rank(s.name, _SENTENCE_NAMES)
        score = ((50 - r) if r is not None else 0) + 20 * s.punct_ratio + s.bold_ratio * 5
        if r is None and s.punct_ratio < 0.3:
            continue
        if best is None or score > best[0]:
            best = (score, s.name, s.bold_ratio)
    if best:
        m.sentence = best[1]
        if not m.word and best[2] >= 0.5:
            m.word_from_bold = True
    # Reading field (optional, used to disambiguate homographs).
    best_r = None
    for s in stats:
        low = s.name.lower()
        if s.name in (m.word, m.sentence) or "sentence" in low or s.jp_ratio < 0.6:
            continue
        for rank, cand in enumerate(_READING_NAMES):
            if cand in low and (best_r is None or rank < best_r[0]):
                best_r = (rank, s.name)
    if best_r:
        m.reading = best_r[1]
    m.reason = "; ".join(f"{s.name}: jp={s.jp_ratio:.2f} len={s.avg_len:.1f} punct={s.punct_ratio:.2f}"
                         for s in stats if s.jp_ratio > 0)
    return m


def parse_map_overrides(specs: list[str]) -> dict[str, dict[str, str]]:
    """``"Note Type:word=Expression,sentence=Sentence,reading=Reading"`` → dict."""
    out: dict[str, dict[str, str]] = {}
    for spec in specs:
        nt, _, rest = spec.rpartition(":")
        d = {}
        for kv in rest.split(","):
            k, _, v = kv.partition("=")
            if k.strip() and v.strip():
                d[k.strip()] = v.strip()
        out[nt.strip()] = d
    return out


def direction_for_template(name: str) -> str:
    low = name.lower()
    if re.search(r"produc|recall|output|write|reverse|e\s*[→>-]+\s*j|en\s*[→>-]+\s*j|english\s*[→>-]|meaning\s*[→>-]", low):
        return "produce"
    return "recognize"


# ---- FSRS reconstruction --------------------------------------------------------------------


def _ts(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def card_from_history(
    revlog: list[sqlite3.Row], card_row: sqlite3.Row, scheduler: Scheduler
) -> Card | None:
    reviews = [r for r in revlog if r["ease"] and r["type"] in (0, 1, 2, 3)]
    if not reviews:
        return None
    data = {}
    if "data" in card_row.keys() and card_row["data"]:
        try:
            data = json.loads(card_row["data"])
        except (ValueError, TypeError):
            data = {}
    last = _ts(reviews[-1]["id"])
    if data.get("s") and data.get("d"):
        ivl_days = max(int(card_row["ivl"] or 0), 0)
        state = State.Review if card_row["type"] in (2, 3) or ivl_days > 0 else State.Learning
        return Card(state=state, step=None if state == State.Review else 0,
                    stability=float(data["s"]), difficulty=float(data["d"]),
                    last_review=last, due=last + timedelta(days=max(ivl_days, 1)))
    card = Card()
    for r in reviews:
        rating = Rating(min(max(int(r["ease"]), 1), 4))
        card, _ = scheduler.review_card(card, rating, review_datetime=_ts(r["id"]))
    return card


# ---- import -------------------------------------------------------------------------------


@dataclass
class ImportSummary:
    path: str
    notetypes: dict[str, dict] = field(default_factory=dict)
    notes_seen: int = 0
    notes_mapped: int = 0
    items: int = 0
    cards_created: int = 0
    cards_updated: int = 0
    cards_without_reviews: int = 0
    unmatched_words: list[str] = field(default_factory=list)
    examples: int = 0
    cooccurrence_evidence: int = 0
    migrated: bool = False

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["unmatched_words"] = self.unmatched_words[:50]
        d["unmatched_count"] = len(self.unmatched_words)
        return d


def _resolve_key(tok: Tokenizer, word: str, reading: str | None) -> str | None:
    word = word.strip().strip("〜~")
    if not word or not has_japanese(word):
        return None
    if reading:
        target = kata_to_hira(re.sub(r"\s+", "", reading))
        for k in tok.dictionary_keys(word):
            if k.split("|")[1] == target:
                return k
    return tok.lemma_key(word)


def import_apkg(
    path: Path,
    model: KnowledgeModel,
    tokenizer: Tokenizer,
    *,
    migrate: bool = False,
    overrides: dict[str, dict[str, str]] | None = None,
    dry_run: bool = False,
    desired_retention: float = 0.9,
) -> ImportSummary:
    coll, tmp = open_collection(path)
    try:
        return _import(coll, path, model, tokenizer, migrate, overrides or {}, dry_run, desired_retention)
    finally:
        coll.close()
        if tmp:
            tmp.cleanup()


def _import(coll, path, model, tokenizer, migrate, overrides, dry_run, desired_retention) -> ImportSummary:
    coll.row_factory = sqlite3.Row
    summary = ImportSummary(str(path), migrated=migrate)
    notetypes = read_notetypes(coll)
    counts = Counter(r[0] for r in coll.execute("SELECT mid FROM notes"))
    mappings: dict[int, Mapping] = {}
    for mid, nt in notetypes.items():
        if not counts.get(mid):
            continue
        m = detect_mapping(coll, nt)
        if nt.name in overrides:
            o = overrides[nt.name]
            m.word = o.get("word", m.word)
            m.sentence = o.get("sentence", m.sentence)
            m.reading = o.get("reading", m.reading)
            m.word_from_bold = o.get("word_from_bold", "false").lower() == "true" or (
                not m.word and bool(m.sentence)
            )
        mappings[mid] = m
        sample = coll.execute("SELECT flds FROM notes WHERE mid = ? LIMIT 3", (mid,)).fetchall()
        samples = []
        for (flds,) in sample:
            vals = dict(zip(nt.fields, flds.split("\x1f"), strict=False))
            samples.append({
                "word": clean_field(vals.get(m.word, "")) if m.word else
                ", ".join(bold_spans(vals.get(m.sentence or "", ""))),
                "sentence": clean_field(vals.get(m.sentence, ""))[:80] if m.sentence else None,
            })
        summary.notetypes[nt.name] = {
            "notes": counts[mid],
            "word": m.word,
            "reading": m.reading,
            "sentence": m.sentence,
            "word_from_bold": m.word_from_bold,
            "usable": m.usable(),
            "templates": {str(k): f"{v} → {direction_for_template(v)}" for k, v in nt.templates.items()},
            "samples": samples,
        }
    if dry_run:
        summary.notes_seen = sum(counts.values())
        return summary

    scheduler = Scheduler(desired_retention=desired_retention, enable_fuzzing=False)
    revlog_by_card: dict[int, list] = defaultdict(list)
    for r in coll.execute("SELECT id, cid, ease, ivl, type, time FROM revlog ORDER BY id"):
        revlog_by_card[r["cid"]].append(r)
    cards_by_note: dict[int, list] = defaultdict(list)
    card_cols = [c[1] for c in coll.execute("PRAGMA table_info(cards)")]
    sel = "id, nid, ord, type, queue, ivl, reps, lapses" + (", data" if "data" in card_cols else "")
    for r in coll.execute(f"SELECT {sel} FROM cards"):
        cards_by_note[r["nid"]].append(r)

    conn = model.conn
    now = iso()
    items_seen: set[str] = set()
    cooc_done: set[str] = {
        r[0] for r in conn.execute("SELECT item_key FROM exposure WHERE event = 'sentence_card_mature'")
    }
    for note in coll.execute("SELECT id, mid, flds FROM notes"):
        summary.notes_seen += 1
        m = mappings.get(note["mid"])
        if not m or not m.usable():
            continue
        nt = notetypes[note["mid"]]
        vals = dict(zip(nt.fields, note["flds"].split("\x1f"), strict=False))
        words: list[str] = []
        if m.word:
            w = clean_field(vals.get(m.word, ""))
            if w:
                words.append(w)
        if not words and m.word_from_bold and m.sentence:
            words = bold_spans(vals.get(m.sentence, ""))[:1]
        if not words:
            continue
        reading = reading_from_field(vals.get(m.reading, "")) if m.reading else None
        key = _resolve_key(tokenizer, words[0], reading)
        if not key:
            summary.unmatched_words.append(words[0])
            continue
        summary.notes_mapped += 1
        if key not in items_seen:
            items_seen.add(key)
        sentence = clean_field(vals.get(m.sentence, "")) if m.sentence else ""
        if sentence and len(sentence) <= 200:
            cur = conn.execute(
                "INSERT OR IGNORE INTO example(item_key, sentence, source) VALUES (?,?,?)",
                (key, sentence, f"anki:{note['id']}"),
            )
            summary.examples += cur.rowcount

        best_stability = 0.0
        for c in cards_by_note.get(note["id"], []):
            direction = direction_for_template(nt.templates.get(c["ord"], ""))
            fcard = card_from_history(revlog_by_card.get(c["id"], []), c, scheduler)
            if fcard is None:
                summary.cards_without_reviews += 1
                continue
            suspended = 1 if (c["queue"] < 0 or not migrate) else 0
            best_stability = max(best_stability, fcard.stability or 0.0)
            existing = conn.execute(
                "SELECT id, fsrs_json FROM card WHERE item_key = ? AND direction = ?", (key, direction)
            ).fetchone()
            if existing:
                old = Card.from_json(existing["fsrs_json"])
                if (old.stability or 0) >= (fcard.stability or 0):
                    continue
                conn.execute(
                    "UPDATE card SET fsrs_json=?, due=?, state=?, reps=?, lapses=?, origin=?, suspended=? WHERE id=?",
                    (fcard.to_json(), iso(fcard.due), int(fcard.state), c["reps"], c["lapses"],
                     f"anki:{c['id']}", suspended, existing["id"]),
                )
                summary.cards_updated += 1
            else:
                conn.execute(
                    "INSERT INTO card(item_key, direction, fsrs_json, due, state, reps, lapses, origin, suspended, created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (key, direction, fcard.to_json(), iso(fcard.due), int(fcard.state), c["reps"],
                     c["lapses"], f"anki:{c['id']}", suspended, now),
                )
                summary.cards_created += 1
            conn.execute(
                "INSERT INTO learner_item(item_key, source, first_seen, last_seen, updated_at) VALUES (?,?,?,?,?)"
                " ON CONFLICT(item_key) DO UPDATE SET last_seen=excluded.last_seen, updated_at=excluded.updated_at",
                (key, "anki", now, now, now),
            )
        # Words around a well-learned sentence card were (nearly) known when it was mined.
        if sentence and best_stability >= 21:
            for t in tokenizer.tokenize(sentence):
                if not t.countable or t.pos0 not in CONTENT_POS0 or t.key == key or t.is_proper:
                    continue
                if t.key in cooc_done:
                    continue
                cooc_done.add(t.key)
                model.apply_evidence(t.key, "sentence_card_mature", delta=EVIDENCE["sentence_card_mature"],
                                     source="anki", commit=False)
                summary.cooccurrence_evidence += 1
    summary.items = len(items_seen)
    conn.execute(
        "INSERT INTO anki_import(path, imported_at, summary_json) VALUES (?,?,?)",
        (str(path), now, json.dumps(summary.to_dict(), ensure_ascii=False)),
    )
    conn.commit()
    model.reload()
    return summary
