from fluency_engine.nlp.kana import furigana_segments, hira_to_kata, kata_to_hira
from fluency_engine.nlp.tokenizer import get_tokenizer, parse_key, split_sentences


def test_kana_conversion():
    assert kata_to_hira("ケーキ") == "けーき"
    assert hira_to_kata("けーき") == "ケーキ"


def test_furigana_alignment():
    assert furigana_segments("話し合っ", "はなしあっ") == [("話", "はな"), ("し", None), ("合", "あ"), ("っ", None)]
    assert furigana_segments("経済", "けいざい") == [("経済", "けいざい")]
    assert furigana_segments("ケーキ", "けーき") == [("ケーキ", None)]
    # Unalignable readings fall back to a single segment.
    assert furigana_segments("今日", "きょう") == [("今日", "きょう")]


def test_lexeme_keys_fold_inflection_and_spelling():
    tok = get_tokenizer()
    keys = [t.key for t in tok.tokenize("分からなかった") if t.countable]
    assert keys[0] == "lex:分かる|わかる|動詞"
    assert tok.lemma_key("わかる") == "lex:分かる|わかる|動詞"


def test_homographs_are_distinct():
    tok = get_tokenizer()
    hou = [t for t in tok.tokenize("こっちの方がいい") if t.surface == "方"][0]
    kata = [t for t in tok.tokenize("あの方は先生です") if t.surface == "方"][0]
    assert hou.key != kata.key
    assert parse_key(hou.key)[1] == "ほう"
    assert parse_key(kata.key)[1] == "かた"


def test_countable_excludes_punctuation_and_numbers():
    toks = get_tokenizer().tokenize("2026年、猫を3匹見た。")
    counted = [t.surface for t in toks if t.countable]
    assert "、" not in counted and "。" not in counted
    assert "2026" not in counted and "3" not in counted
    assert "猫" in counted


def test_long_text_is_chunked():
    text = "これはテストです。" * 2000  # ~18k chars, beyond Sudachi's input limit
    toks = get_tokenizer().tokenize(text)
    assert toks[-1].end == len(text)


def test_split_sentences_keeps_quotes():
    assert split_sentences("「行こう。」と言った。次だ！") == ["「行こう。」", "と言った。", "次だ！"]
