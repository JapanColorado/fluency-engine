"""Anki importer tests against synthetic collections in both export formats."""

import json
import sqlite3
import time
import zipfile

import pytest

from fluency_engine.importers.anki import (
    clean_field,
    detect_mapping,
    direction_for_template,
    import_apkg,
    open_collection,
    read_notetypes,
)

DAY_MS = 86_400_000

LAPIS_FIELDS = ["Expression", "ExpressionFurigana", "ExpressionReading", "MainDefinition", "Sentence",
                "SentenceFurigana", "Picture"]
CORE_FIELDS = ["Optimized-Voc-Index", "Vocabulary-Kanji", "Vocabulary-Furigana", "Vocabulary-Kana",
               "Vocabulary-English", "Expression", "Sentence-English"]

LAPIS_NOTES = [
    ["誘惑", "誘惑[ゆうわく]", "ゆうわく", "temptation", "甘い<b>誘惑</b>に負けてしまった。", "", ""],
    ["世帯", "世帯[せたい]", "せたい", "household", "この町の<b>世帯</b>数は増えている。", "", ""],
    ["方", "方[かた]", "かた", "person", "あの<b>方</b>は先生です。", "", ""],
]
CORE_NOTES = [
    ["1", "経済", " 経済[けいざい]", "けいざい", "economy", "日本の経済は大きい。", "Japan's economy is big."],
    ["2", "当選", " 当選[とうせん]", "とうせん", "winning", "宝くじに当選した。", "I won the lottery."],
]


def _schema11(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE col (id integer primary key, crt integer, mod integer, scm integer, ver integer, dty integer,
        usn integer, ls integer, conf text, models text, decks text, dconf text, tags text);
    CREATE TABLE notes (id integer primary key, guid text, mid integer, mod integer, usn integer, tags text,
        flds text, sfld text, csum integer, flags integer, data text);
    CREATE TABLE cards (id integer primary key, nid integer, did integer, ord integer, mod integer, usn integer,
        type integer, queue integer, due integer, ivl integer, factor integer, reps integer, lapses integer,
        left integer, odue integer, odid integer, flags integer, data text);
    CREATE TABLE revlog (id integer primary key, cid integer, usn integer, ease integer, ivl integer,
        lastIvl integer, factor integer, time integer, type integer);
    """)
    return c


def _fill(c, notetypes, schema18=False):
    now = int(time.time() * 1000)
    nid = cid = 1000
    for mid, (_name, _fields, templates, notes) in enumerate(notetypes, start=1):
        for n in notes:
            nid += 1
            c.execute("INSERT INTO notes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (nid, f"g{nid}", mid, 0, 0, "", "\x1f".join(n), n[0], 0, 0, ""))
            for ord_, _t in enumerate(templates):
                cid += 1
                data = json.dumps({"s": 30.0, "d": 5.0}) if (nid % 2 and ord_ == 0) else ""
                c.execute("INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (cid, nid, 1, ord_, 0, 0, 2, 2, 0, 30, 2500, 4, 0, 0, 0, 0, 0, data))
                for k, ease in enumerate([3, 3, 3, 3]):
                    c.execute("INSERT INTO revlog VALUES (?,?,?,?,?,?,?,?,?)",
                              (now - (40 - k * 10) * DAY_MS + cid, cid, 0, ease, 10, 1, 2500, 5000,
                               0 if k == 0 else 1))
    if schema18:
        c.executescript("""
        CREATE TABLE notetypes (id integer primary key, name text, mtime_secs integer, usn integer, config blob);
        CREATE TABLE fields (ntid integer, ord integer, name text, config blob);
        CREATE TABLE templates (ntid integer, ord integer, name text, mtime_secs integer, usn integer, config blob);
        """)
        for mid, (name, fields, templates, _n) in enumerate(notetypes, start=1):
            c.execute("INSERT INTO notetypes VALUES (?,?,0,0,'')", (mid, name))
            for i, f in enumerate(fields):
                c.execute("INSERT INTO fields VALUES (?,?,?,'')", (mid, i, f))
            for i, t in enumerate(templates):
                c.execute("INSERT INTO templates VALUES (?,?,?,0,0,'')", (mid, i, t))
    else:
        models = {str(mid): {"name": name, "type": 0,
                             "flds": [{"name": f, "ord": i} for i, f in enumerate(fields)],
                             "tmpls": [{"name": t, "ord": i} for i, t in enumerate(templates)]}
                  for mid, (name, fields, templates, _n) in enumerate(notetypes, start=1)}
        c.execute("INSERT INTO col VALUES (1,0,0,0,11,0,0,0,'{}',?,'{}','{}','{}')", (json.dumps(models),))
    c.commit()


NOTETYPES = [
    ("Lapis", LAPIS_FIELDS, ["Mining Card"], LAPIS_NOTES),
    ("Japanese Core 2k/6k", CORE_FIELDS, ["Recognition", "Production"], CORE_NOTES),
]


@pytest.fixture(params=["anki21", "anki21b"])
def apkg(request, tmp_path):
    db = tmp_path / "coll.sqlite"
    c = _schema11(db)
    _fill(c, NOTETYPES, schema18=request.param == "anki21b")
    c.close()
    out = tmp_path / "deck.apkg"
    with zipfile.ZipFile(out, "w") as zf:
        if request.param == "anki21b":
            import zstandard

            zf.writestr("collection.anki21b", zstandard.ZstdCompressor().compress(db.read_bytes()))
            zf.writestr("collection.anki2", b"stub: please update Anki")
        else:
            zf.writestr("collection.anki21", db.read_bytes())
        zf.writestr("media", "{}")
    return out


def test_clean_field_handles_markup():
    assert clean_field(" 経済[けいざい]は<b>大事</b>[sound:x.mp3]") == "経済は大事"
    assert clean_field("<ruby>漢字<rt>かんじ</rt></ruby>&nbsp;です") == "漢字 です"
    assert clean_field("{{c1::誘惑::hint}}に負けた") == "誘惑に負けた"


def test_template_direction():
    assert direction_for_template("Recognition") == "recognize"
    assert direction_for_template("Production") == "produce"
    assert direction_for_template("Mining Card") == "recognize"
    assert direction_for_template("English → Japanese") == "produce"


def test_mapping_detection(apkg):
    conn, tmp = open_collection(apkg)
    try:
        nts = {nt.name: nt for nt in read_notetypes(conn).values()}
        lapis = detect_mapping(conn, nts["Lapis"])
        assert (lapis.word, lapis.sentence, lapis.reading) == ("Expression", "Sentence", "ExpressionReading")
        core = detect_mapping(conn, nts["Japanese Core 2k/6k"])
        # In Core decks "Expression" is the *sentence*; the word is Vocabulary-Kanji.
        assert core.word == "Vocabulary-Kanji"
        assert core.sentence == "Expression"
    finally:
        conn.close()
        if tmp:
            tmp.cleanup()


def test_import_creates_cards_examples_and_evidence(apkg, app):
    s = import_apkg(apkg, app.model, app.tokenizer)
    assert s.notes_mapped == 5
    assert not s.unmatched_words
    # 3 Lapis cards + 2 Core notes × 2 templates
    assert s.cards_created == 7
    keys = {r[0] for r in app.conn.execute("SELECT DISTINCT item_key FROM card")}
    assert "lex:方|かた|名詞" in keys  # the reading field disambiguated the homograph
    assert "lex:経済|けいざい|名詞" in keys
    dirs = {r[0] for r in app.conn.execute("SELECT direction FROM card WHERE item_key = 'lex:経済|けいざい|名詞'")}
    assert dirs == {"recognize", "produce"}
    # Evidence-only by default: imported cards are suspended in Echo but inform the model.
    assert app.conn.execute("SELECT COUNT(*) FROM card WHERE suspended = 0").fetchone()[0] == 0
    assert app.model.p_known("lex:誘惑|ゆうわく|名詞") > 0.9
    assert app.conn.execute("SELECT COUNT(*) FROM example").fetchone()[0] >= 5
    assert s.cooccurrence_evidence > 0


def test_reimport_is_idempotent_and_migrate_activates(apkg, app):
    import_apkg(apkg, app.model, app.tokenizer)
    s2 = import_apkg(apkg, app.model, app.tokenizer, migrate=True)
    assert s2.cards_created == 0
    total = app.conn.execute("SELECT COUNT(*) FROM card").fetchone()[0]
    assert total == 7


def test_dry_run_writes_nothing(apkg, app):
    s = import_apkg(apkg, app.model, app.tokenizer, dry_run=True)
    assert s.notetypes["Lapis"]["word"] == "Expression"
    assert app.conn.execute("SELECT COUNT(*) FROM card").fetchone()[0] == 0
