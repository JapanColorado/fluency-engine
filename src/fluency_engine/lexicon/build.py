"""Build ``lexicon.sqlite`` from JMdict + the committed frequency list + pseudo-words."""

from __future__ import annotations

import gzip
import json
import sqlite3
from pathlib import Path

from ..db import connect, iso
from ..nlp.kana import has_kanji, hira_to_kata, is_all_kana, is_all_katakana, kanji_in, kata_to_hira
from ..nlp.tokenizer import FUNCTION_POS0, parse_key
from .frequency import read_frequency_tsv
from .jmdict import iter_entries

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE jmdict_entry (
    id INTEGER PRIMARY KEY,
    kanji_json TEXT NOT NULL,
    readings_json TEXT NOT NULL,
    senses_json TEXT NOT NULL,
    common INTEGER NOT NULL
);
CREATE TABLE jmdict_form (
    form TEXT NOT NULL,
    reading TEXT NOT NULL,
    entry_id INTEGER NOT NULL,
    is_kanji INTEGER NOT NULL
);
CREATE INDEX jmdict_form_form ON jmdict_form(form, reading);
CREATE INDEX jmdict_form_reading ON jmdict_form(reading);
CREATE TABLE lexeme (
    key TEXT PRIMARY KEY,
    lemma TEXT NOT NULL,
    reading TEXT NOT NULL,
    pos0 TEXT NOT NULL,
    pos_detail TEXT,
    per_million REAL NOT NULL,
    zipf REAL NOT NULL,
    rank INTEGER NOT NULL,
    counts_json TEXT NOT NULL,  -- per-corpus token counts and document counts
    is_proper INTEGER NOT NULL,
    is_function INTEGER NOT NULL,
    is_loan INTEGER NOT NULL,
    n_kanji INTEGER NOT NULL,
    jmdict_ids TEXT,
    gloss_en TEXT,
    parts TEXT  -- comma-joined keys of split-mode-A units, NULL if atomic
);
CREATE INDEX lexeme_rank ON lexeme(rank);
CREATE TABLE jlpt_word (key TEXT PRIMARY KEY, level INTEGER NOT NULL);  -- 5 = N5 (easiest)
CREATE INDEX lexeme_lemma ON lexeme(lemma);
CREATE TABLE pseudoword (
    form TEXT PRIMARY KEY,
    level_rank INTEGER NOT NULL
);
"""


# Sudachi coarse POS -> substrings of JMdict POS descriptions that are compatible.
POS_COMPAT = {
    "助詞": ("particle", "conjunction"),
    "助動詞": ("auxiliary", "copula", "suffix"),
    "動詞": ("verb",),
    "形容詞": ("adjective (keiyoushi)", "auxiliary adjective"),
    "形状詞": ("adjectival nouns", "noun"),
    "名詞": ("noun", "counter"),
    "副詞": ("adverb",),
    "代名詞": ("pronoun",),
    "連体詞": ("pre-noun", "adjectival"),
    "接続詞": ("conjunction",),
    "感動詞": ("interjection",),
    "接頭辞": ("prefix",),
    "接尾辞": ("suffix", "counter"),
}


def pos_compatible(pos0: str, sense_pos: list[str]) -> bool:
    wanted = POS_COMPAT.get(pos0)
    if not wanted:
        return True
    return any(w in p for p in sense_pos for w in wanted)


def _candidates(conn: sqlite3.Connection, lemma: str, reading: str) -> list[tuple[int, int]]:
    """(entry_id, strategy) pairs; lower strategy = more specific match."""
    out: list[tuple[int, int]] = []
    # JMdict stores loanword readings in katakana; Sudachi keys use hiragana.
    for r in conn.execute(
        "SELECT entry_id, is_kanji FROM jmdict_form WHERE form = ? AND reading IN (?, ?)",
        (lemma, reading, hira_to_kata(reading)),
    ):
        out.append((r[0], 0 if r[1] or not has_kanji(lemma) else 1))
    if has_kanji(lemma):
        out += [(r[0], 2) for r in conn.execute(
            "SELECT entry_id FROM jmdict_form WHERE form = ? AND is_kanji = 1", (lemma,))]
    if is_all_kana(lemma):
        out += [(r[0], 3) for r in conn.execute(
            "SELECT entry_id FROM jmdict_form WHERE reading IN (?, ?)",
            (kata_to_hira(lemma), hira_to_kata(lemma)))]
    return out


def match_entry_ids(conn: sqlite3.Connection, lemma: str, reading: str, pos0: str | None = None) -> list[int]:
    """JMdict entries for a Sudachi lemma, best first.

    Ranks by part-of-speech compatibility (so the particle に doesn't match 荷 "load"),
    then match specificity, then (for kana lemmas) entries whose headword is kana or
    that are usually written in kana, then JMdict's "common" flag.
    """
    best: dict[int, int] = {}
    for eid, strat in _candidates(conn, lemma, reading):
        best[eid] = min(strat, best.get(eid, 9))
    if not best:
        return []
    scored = []
    for eid, strat in best.items():
        row = conn.execute("SELECT kanji_json, senses_json, common FROM jmdict_entry WHERE id = ?",
                           (eid,)).fetchone()
        kanji = json.loads(row[0])
        senses = json.loads(row[1])
        pos_ok = any(pos_compatible(pos0, s["pos"]) for s in senses) if pos0 else True
        kana_head = is_all_kana(lemma) and (
            not kanji or any("usually written using kana" in m for s in senses[:1] for m in s.get("misc", []))
        )
        scored.append((-(4 * pos_ok) + strat - 2 * kana_head - row[2], eid))
    scored.sort()
    return [eid for _, eid in scored[:3]]


def gloss_summary(senses: list[dict], pos0: str | None = None, max_senses: int = 3,
                  max_glosses: int = 3) -> str:
    """Short English gloss, preferring senses whose POS matches the token."""
    if pos0:
        matching = [s for s in senses if pos_compatible(pos0, s["pos"])]
        senses = matching or senses
    return "; ".join(", ".join(s["gloss"][:max_glosses]) for s in senses[:max_senses])


def load_jlpt(conn: sqlite3.Connection, jlpt_files: dict[int, Path], tok) -> int:
    """Map JLPT list entries to lexeme keys (reading-aware); keep the easiest level per key."""
    import csv

    levels: dict[str, int] = {}
    for level, path in jlpt_files.items():
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                expr = (row.get("expression") or "").split(";")[0].strip()
                reading = kata_to_hira((row.get("reading") or "").split(";")[0].strip())
                if not expr:
                    continue
                key = next((k for k in tok.dictionary_keys(expr) if k.split("|")[1] == reading), None)
                key = key or tok.lemma_key(expr)
                if key:
                    levels[key] = max(levels.get(key, 0), level)
    conn.executemany("INSERT OR REPLACE INTO jlpt_word VALUES (?, ?)", levels.items())
    return len(levels)


def build_lexicon(
    out_path: Path,
    jmdict_path: Path,
    freq_path: Path,
    pseudo_path: Path | None = None,
    progress=print,
    jlpt_files: dict[int, Path] | None = None,
) -> dict:
    tmp = out_path.with_suffix(".building")
    if tmp.exists():
        tmp.unlink()
    conn = connect(tmp)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.executescript(SCHEMA)

    progress("parsing JMdict…")
    n_entries = 0
    with conn:
        for e in iter_entries(jmdict_path):
            senses = [s.to_dict() for s in e.senses]
            conn.execute(
                "INSERT INTO jmdict_entry VALUES (?,?,?,?,?)",
                (
                    e.id,
                    json.dumps(e.kanji, ensure_ascii=False),
                    json.dumps(e.readings, ensure_ascii=False),
                    json.dumps(senses, ensure_ascii=False),
                    int(e.common),
                ),
            )
            forms = []
            for r in e.readings:
                allowed = e.reading_restr.get(r, e.kanji)
                for k in allowed:
                    forms.append((k, r, e.id, 1))
                forms.append((r, r, e.id, 0))
            conn.executemany("INSERT INTO jmdict_form VALUES (?,?,?,?)", forms)
            n_entries += 1
    progress(f"  {n_entries} JMdict entries")

    progress("loading frequency list…")
    from ..nlp.tokenizer import get_tokenizer

    tok = get_tokenizer()
    freq_header, rows = read_frequency_tsv(freq_path)
    n_lex = 0
    with conn:
        batch = []
        for r in rows:
            lemma, reading, pos0 = parse_key(r.key)
            ids = match_entry_ids(conn, lemma, reading, pos0)
            gloss = None
            if ids:
                senses = json.loads(
                    conn.execute("SELECT senses_json FROM jmdict_entry WHERE id = ?", (ids[0],)).fetchone()[0]
                )
                gloss = gloss_summary(senses, pos0)
            batch.append(
                (
                    r.key,
                    lemma,
                    reading,
                    pos0,
                    r.pos_detail,
                    r.per_million,
                    r.zipf,
                    r.rank,
                    json.dumps({"n": r.counts, "cd": r.cds}, separators=(",", ":")),
                    int("固有名詞" in r.pos_detail),
                    int(pos0 in FUNCTION_POS0),
                    int(is_all_katakana(lemma)),
                    len(kanji_in(lemma)),
                    ",".join(map(str, ids)) or None,
                    gloss,
                    ",".join(tok.parts(lemma)) or None,
                )
            )
            if len(batch) >= 5000:
                conn.executemany("INSERT INTO lexeme VALUES (" + ",".join("?" * 16) + ")", batch)
                n_lex += len(batch)
                batch = []
        if batch:
            conn.executemany("INSERT INTO lexeme VALUES (" + ",".join("?" * 16) + ")", batch)
            n_lex += len(batch)
    progress(f"  {n_lex} lexemes")

    n_pseudo = 0
    if pseudo_path and pseudo_path.exists():
        with conn, gzip.open(pseudo_path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("#") or not line.strip():
                    continue
                form, level = line.rstrip("\n").split("\t")
                hit = conn.execute("SELECT 1 FROM jmdict_form WHERE form = ? LIMIT 1", (form,)).fetchone()
                if hit:
                    continue
                conn.execute("INSERT OR IGNORE INTO pseudoword VALUES (?, ?)", (form, int(level)))
                n_pseudo += 1
    progress(f"  {n_pseudo} pseudo-words")

    n_jlpt = 0
    if jlpt_files:
        with conn:
            n_jlpt = load_jlpt(conn, jlpt_files, tok)
        progress(f"  {n_jlpt} JLPT-listed words")

    with conn:
        for k, v in {
            "frequency_corpora": freq_header,
            "built_at": iso(),
            "n_lexemes": str(n_lex),
            "n_jmdict": str(n_entries),
            "n_pseudo": str(n_pseudo),
            "n_jlpt": str(n_jlpt),
        }.items():
            conn.execute("INSERT INTO meta VALUES (?, ?)", (k, v))
    conn.execute("VACUUM")
    conn.close()
    tmp.replace(out_path)
    return {"lexemes": n_lex, "jmdict_entries": n_entries, "pseudowords": n_pseudo, "jlpt_words": n_jlpt}
